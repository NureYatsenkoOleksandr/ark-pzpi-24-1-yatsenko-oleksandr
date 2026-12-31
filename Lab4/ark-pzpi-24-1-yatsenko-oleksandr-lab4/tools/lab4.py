"""Step-by-step demonstration of the IoT client for lab 4. Every step waits for Enter.

    docker compose run --rm --build lab4

The virtual sensor runs the same core as the ESP32 firmware; the requests are real calls to the API.
"""

import argparse
import getpass
import json
import os
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime

import httpx

p = argparse.ArgumentParser(description="Покрокова демонстрація IoT-клієнта ParcelPass")
p.add_argument("url")
p.add_argument("email")
p.add_argument("--bin", required=True, help="каталог із програмами sensor і core_tests")
p.add_argument("--ca", help="кореневий сертифікат, якщо він не публічний")
p.add_argument("--auto", action="store_true", help="не чекати на Enter")
args = p.parse_args()

BOLD, DIM, GREEN, RED, CYAN, OFF = "\033[1m", "\033[90m", "\033[32m", "\033[31m", "\033[36m", "\033[0m"
KINDS = {"shock": "удар", "open": "відкрито", "close": "закрито", "low_battery": "низький заряд", "boot": "запуск"}
verify = ssl.create_default_context(cafile=args.ca) if args.ca else True
http = httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", verify=verify, timeout=60)
run = secrets.token_hex(3).upper()


def pause() -> None:
    if not args.auto:
        input(f"{DIM}Enter — далі{OFF}")
        print("\033[1A\033[2K", end="", flush=True)  # remove the prompt line


def section(title: str) -> None:
    pause()
    print(f"\033[2J\033[H{BOLD}{title}{OFF}\n")


def action(text: str) -> None:
    """Announce a step and wait for Enter before it happens."""
    print(f"{CYAN}{text}{OFF}")
    pause()


def note(text: str, color: str = "") -> None:
    print(f"  {color}{text}{OFF if color else ''}")


def login(email: str, password: str) -> dict:
    r = http.post("/auth/login", json={"email": email, "password": password})
    if r.status_code != 200:
        sys.exit(f"Вхід не вдався: {r.text}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def call(who: dict, method: str, path: str, body: dict | None = None, **params):
    r = http.request(method, path, json=body, headers=who, params=params)
    if r.status_code >= 400:
        sys.exit(f"{method} {path}: {r.status_code} {r.text}")
    return r.json() if r.content else None


def request(text: str, who: dict, method: str, path: str, body: dict | None, show: tuple) -> dict:
    """Show a request of the dispatcher, send it after Enter and show the answer."""
    print(f"{CYAN}{text}{OFF}\n  {method} {path}" + (f" {json.dumps(body)}" if body else ""))
    pause()
    data = call(who, method, path, body)
    note(f"{GREEN}ok{OFF} " + json.dumps({k: data[k] for k in show}, ensure_ascii=False))
    print()
    return data


class Sensor:
    """The firmware core in a separate process. The files in `flash` play the role of flash memory."""

    def __init__(self, flash: str):
        self.flash = flash
        self.online = True
        self.last_batch: dict | None = None
        self.power_on()

    def power_on(self) -> None:
        self.process = subprocess.Popen([os.path.join(args.bin, "sensor"), self.flash], text=True, bufsize=1,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def power_off(self) -> None:
        self.process.kill()  # sudden loss of power: nothing can be saved at this moment
        self.process.wait()

    def send(self, command: str) -> str:
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        answer = self.process.stdout.readline().strip()
        if not answer:
            sys.exit("Віртуальний датчик зупинився")
        return answer

    def buffer(self) -> str:
        s = json.loads(self.send("status"))
        return f"у буфері: подій {s['events']}, вимірів температури {s['readings']}"

    def upload(self, command: str = "tick") -> bool:
        """Send a batch if it is time to do so, as the firmware does. Returns True after a delivery."""
        answer = self.send(command)
        if answer == "wait":
            return False
        batch = json.loads(answer)
        if not self.online:
            self.send("fail")
            note("Сервер недоступний, дані лишаються в буфері", RED)
            return False
        r = self.post(batch)
        self.last_batch = batch
        events = ", ".join(KINDS[e["kind"]] + (f" {e['peak_g']:.1f} g" if e.get("peak_g") else "") for e in batch["events"])
        note(f"Пакет: події [{events or 'немає'}], вимірів {len(batch['readings'])}")
        note(f"Сервер: {GREEN}200{OFF}, прийнято {r['accepted']}, повторів {r['duplicates']}")
        if self.send("ok " + json.dumps(r, separators=(",", ":"))) == "new config":
            s = json.loads(self.send("status"))
            note(f"Отримано конфігурацію №{s['config_version']}: поріг удару {s['shock_report_g']} g", GREEN)
        return True

    @staticmethod
    def post(batch: dict) -> dict:
        r = http.post("/telemetry/batch", json=batch,
                      headers={"X-Device-Serial": device["serial"], "X-Device-Key": device["key"]})
        r.raise_for_status()
        return r.json()


def configure(name: str, value: str, shown: str | None = None) -> None:
    ok = sensor.send(f"set {name}={value}") == "ok"
    note(f"{name}={shown or value}  ->  " + (f"{GREEN}ok{OFF}" if ok else f"{RED}error{OFF}"))


def shock(peak_g: float) -> None:
    before = json.loads(sensor.send("status"))["events"]
    after = json.loads(sensor.send(f"shock {peak_g}"))["events"]
    if after > before:
        note("Удар зареєстровано")
    else:
        note("Слабше за поріг, подію не створено")


admin = login(args.email, os.environ.get("PARCELPASS_PASSWORD") or getpass.getpass("Пароль адміністратора: "))
points = [call(admin, "POST", "/points", {"code": f"{c}{run}", "name": n, "kind": "branch", "address": n, "lat": la, "lon": lo})
          for c, n, la, lo in (("KH", "Харків", 49.99, 36.23), ("KY", "Київ", 50.45, 30.52))]
carrier = call(admin, "POST", "/carriers", {"code": f"A{run}", "name": f"Альфа {run}"})


def make_user(name: str, role: str, **extra) -> dict:
    password, email = secrets.token_urlsafe(12), f"{name}-{run.lower()}@example.com"
    call(admin, "POST", "/admin/users", {"email": email, "password": password, "full_name": f"Демо {name}", "role": role} | extra)
    return login(email, password)


sender, operator = make_user("sender", "customer"), make_user("alfa", "operator", carrier_id=carrier["id"])
shipment = call(sender, "POST", "/shipments", {
    "recipient_name": "Демо Отримувач", "recipient_phone": "+380000000000", "origin_point_id": points[0]["id"],
    "destination_point_id": points[1]["id"], "description": "Лабораторний прилад", "weight_g": 1800,
    "declared_value": "5000.00", "shock_limit_g": 5, "temp_min_c": 2, "temp_max_c": 8})
sid, seal = shipment["id"], f"SEAL-{run}"
call(operator, "POST", f"/shipments/{sid}/seals", {"code": seal})
handoff = call(sender, "POST", f"/shipments/{sid}/handoffs", {"to_carrier_id": carrier["id"], "point_id": points[0]["id"]})
call(operator, "POST", f"/handoffs/{handoff['id']}/accept", {"seal_code_observed": seal, "seal_intact": True})

section("1. Тести ядра прошивки")
action("Запускаємо тести: детектор ударів, геркон, заряд, буфер, розклад передавання")
tests = subprocess.run([os.path.join(args.bin, "core_tests")], capture_output=True, text=True)
note(tests.stdout.strip(), GREEN if tests.returncode == 0 else RED)
print()

section("2. Реєстрація та налаштування датчика")
device = request("Диспетчер реєструє датчик", admin, "POST", "/devices", {"serial": f"SIM-{run}"}, ("id", "serial"))
request("Диспетчер прив'язує датчик до посилки", admin, "POST", f"/devices/{device['id']}/bind", {"shipment_id": sid},
        ("device_id", "shipment_id"))
with tempfile.TemporaryDirectory() as flash:
    sensor = Sensor(flash)
    action("Датчик увімкнено. Записуємо параметри зв'язку")
    configure("wifi_ssid", "Warehouse")
    configure("wifi_pass", "short")
    configure("wifi_pass", secrets.token_hex(8), "********")
    configure("api_url", "http://localhost")
    configure("api_url", args.url.rstrip("/"))
    configure("serial", device["serial"])
    configure("device_key", device["key"], "********")
    applied = sensor.send("apply")
    note(f"Команда apply  ->  {GREEN if applied == 'ok' else RED}{applied}{OFF}")
    print()
    action("Перший сеанс зв'язку")
    sensor.upload()
    print()

    section("3. Реєстрація подій")
    action("Легкий поштовх 2.5 g")
    shock(2.5)
    print()
    action("Удар 8 g")
    shock(8)
    sensor.upload()
    print()
    action("Коробку відкрили й закрили")
    sensor.send("lid open")
    sensor.send("lid closed")
    sensor.upload()
    print()

    section("4. Робота без зв'язку")
    sensor.online = False
    action("Зв'язок зник. Стається удар 14 g, коробку відкривають, датчик вимірює температуру")
    shock(14)
    sensor.send("lid open")
    sensor.send("lid closed")
    sensor.send("temp 5.2")
    sensor.upload()
    note(sensor.buffer())
    print()
    action("Раптово вимикаємо живлення й вмикаємо знову")
    sensor.power_off()
    sensor.power_on()
    note(sensor.buffer() + " (додалася подія «запуск»)")
    sensor.upload()
    print()
    action("Зв'язок відновлено. Датчик сам повторить спробу після паузи")
    sensor.online = True
    started = time.monotonic()
    while not sensor.upload():
        print(f"  {DIM}очікування: {time.monotonic() - started:.0f} с{OFF}", end="", flush=True)
        time.sleep(0.5)
        print("\r\033[2K", end="", flush=True)
    note(sensor.buffer())
    print()
    action("Надсилаємо той самий пакет ще раз")
    r = sensor.post(sensor.last_batch)
    note(f"Сервер: {GREEN}200{OFF}, прийнято {r['accepted']}, повторів {r['duplicates']}")
    print()

    section("5. Віддалене налаштування та заряд")
    request("Диспетчер робить датчик чутливішим", admin, "PATCH", f"/devices/{device['id']}", {"shock_report_g": 2},
            ("config_version", "applied_config_version", "shock_report_g"))
    action("Датчик отримує налаштування у відповіді на черговий пакет")
    sensor.upload("upload")
    print()
    action("Той самий поштовх 2.5 g")
    shock(2.5)
    sensor.upload()
    print()
    action("Батарея розряджається до 3.64 В")
    level = json.loads(sensor.send("battery 3640"))["battery"]
    note(f"Заряд {level} %")
    sensor.upload()
    print()
    sensor.power_off()

section("6. Дані на сервері")
action(f"Події посилки (час UTC): GET /shipments/{sid}/events")
for e in call(sender, "GET", f"/shipments/{sid}/events"):
    moment = datetime.fromisoformat(e["occurred_at"]).astimezone(UTC).strftime("%H:%M:%S")
    note(f"{moment}  {KINDS[e['kind']]}" + (f" {e['peak_g']:.1f} g" if e["peak_g"] else ""))
print()
action(f"Порушення: GET /violations?shipment_id={sid}")
for v in call(admin, "GET", "/violations", shipment_id=sid)["items"]:
    note(json.dumps({k: v[k] for k in ("id", "kind", "severity", "peak_value")}, ensure_ascii=False))
print()
state = next(d for d in call(admin, "GET", "/devices")["items"] if d["id"] == device["id"])
action("Стан датчика: GET /devices")
note(json.dumps({k: state[k] for k in ("serial", "firmware", "battery_pct", "config_version", "applied_config_version")}))
print()
pause()
