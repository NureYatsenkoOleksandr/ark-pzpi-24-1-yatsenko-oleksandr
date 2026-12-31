"""Connects the ESP32 simulated on wokwi.com to this server and shows its data as it arrives.

    docker compose up -d tunnel        # gives the local server a temporary public address
    docker compose run --rm --build wokwi
"""

import argparse
import getpass
import os
import re
import secrets
import ssl
import sys
import time
from datetime import UTC, datetime

import httpx

p = argparse.ArgumentParser(description="Підготовка датчика для симулятора Wokwi і показ його подій")
p.add_argument("url")
p.add_argument("email")
p.add_argument("--ca", help="кореневий сертифікат, якщо він не публічний")
p.add_argument("--public", help="публічна адреса сервера; якщо не задано, програма запитає")
args = p.parse_args()

BOLD, GREEN, RED, CYAN, OFF = "\033[1m", "\033[32m", "\033[31m", "\033[36m", "\033[0m"
KINDS = {"shock": "удар", "open": "відкрито", "close": "закрито", "low_battery": "низький заряд", "boot": "запуск"}
verify = ssl.create_default_context(cafile=args.ca) if args.ca else True
http = httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", verify=verify, timeout=60)
run = secrets.token_hex(3).upper()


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


def make_user(name: str, role: str, **extra) -> dict:
    password, email = secrets.token_urlsafe(12), f"{name}-{run.lower()}@example.com"
    call(admin, "POST", "/admin/users", {"email": email, "password": password, "full_name": f"Демо {name}", "role": role} | extra)
    return login(email, password)


def prepare_shipment() -> int:
    """Create a sealed parcel in the hands of a carrier, so that openings and shocks are violations."""
    points = [call(admin, "POST", "/points", {"code": f"{c}{run}", "name": n, "kind": "branch", "address": n, "lat": la, "lon": lo})
              for c, n, la, lo in (("KH", "Харків", 49.99, 36.23), ("KY", "Київ", 50.45, 30.52))]
    carrier = call(admin, "POST", "/carriers", {"code": f"A{run}", "name": f"Альфа {run}"})
    sender, operator = make_user("sender", "customer"), make_user("alfa", "operator", carrier_id=carrier["id"])
    # The sliders of the simulator give at most 2 g per axis, so the parcel is "fragile".
    shipment = call(sender, "POST", "/shipments", {
        "recipient_name": "Демо Отримувач", "recipient_phone": "+380000000000", "origin_point_id": points[0]["id"],
        "destination_point_id": points[1]["id"], "description": "Лабораторний прилад", "weight_g": 1800,
        "declared_value": "5000.00", "shock_limit_g": 2.5, "temp_min_c": 2, "temp_max_c": 8})
    sid, seal = shipment["id"], f"SEAL-{run}"
    call(operator, "POST", f"/shipments/{sid}/seals", {"code": seal})
    handoff = call(sender, "POST", f"/shipments/{sid}/handoffs", {"to_carrier_id": carrier["id"], "point_id": points[0]["id"]})
    call(operator, "POST", f"/handoffs/{handoff['id']}/accept", {"seal_code_observed": seal, "seal_intact": True})
    return sid


def ask_public_url() -> str:
    text = args.public or input("Вставте адресу з журналу тунелю (https://….trycloudflare.com): ")
    found = re.search(r"https://[A-Za-z0-9.-]+", text)
    if not found:
        sys.exit("Це не адреса https")
    return found[0]


def show_news(seen: dict) -> None:
    """Print what has changed on the server since the previous call."""
    for e in call(admin, "GET", f"/shipments/{sid}/events", after_id=seen["event"]):
        seen["event"] = e["id"]
        moment = datetime.fromisoformat(e["occurred_at"]).astimezone(UTC).strftime("%H:%M:%S")
        print(f"  {moment} UTC  {KINDS[e['kind']]}" + (f" {e['peak_g']:.1f} g" if e["peak_g"] else ""))
    for v in reversed(call(admin, "GET", "/violations", shipment_id=sid)["items"]):
        if v["id"] not in seen["violations"]:
            seen["violations"].add(v["id"])
            print(f"  {RED}порушення №{v['id']}: {v['kind']}, {v['severity']}{OFF}")
    state = next(d for d in call(admin, "GET", "/devices", limit=200)["items"] if d["id"] == device["id"])
    if state["last_seen_at"] != seen["contact"]:
        seen["contact"] = state["last_seen_at"]
        print(f"  {GREEN}датчик на зв'язку{OFF}: прошивка {state['firmware']}, заряд {state['battery_pct']} %, "
              f"налаштування {state['applied_config_version']} із {state['config_version']}")


admin = login(args.email, os.environ.get("PARCELPASS_PASSWORD") or getpass.getpass("Пароль адміністратора: "))
public_url = ask_public_url()
sid = prepare_shipment()
device = call(admin, "POST", "/devices", {"serial": f"WOKWI-{run}"})
call(admin, "POST", f"/devices/{device['id']}/bind", {"shipment_id": sid})
call(admin, "PATCH", f"/devices/{device['id']}", {"temp_period_s": 30, "upload_period_s": 60})

print(f"\n{BOLD}Вставте цей рядок у послідовний порт Wokwi й натисніть Enter:{OFF}\n")
print(f"{CYAN}wifi_ssid=Wokwi-GUEST;api_url={public_url};serial={device['serial']};device_key={device['key']};apply{OFF}\n")
print("Чекаю на дані датчика. Ctrl+C — завершити.")
try:
    seen = {"event": 0, "violations": set(), "contact": None}
    while True:
        show_news(seen)
        time.sleep(2)
except KeyboardInterrupt:
    # The key was visible on the screen, so it must stop working.
    call(admin, "PATCH", f"/devices/{device['id']}", {"is_active": False})
    print("\nДатчик вимкнено, його ключ більше не діє.")
