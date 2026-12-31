"""Step-by-step demonstration of the business logic for lab 3. Every step waits for Enter.

    docker compose run --rm lab3

All requests are real calls to the API. Users with random passwords are created for each run.
"""

import argparse
import getpass
import json
import os
import secrets
import ssl
import subprocess
import sys

import httpx

p = argparse.ArgumentParser(description="Покрокова демонстрація бізнес-логіки ParcelPass")
p.add_argument("url")
p.add_argument("email")
p.add_argument("--sim", required=True, help="шлях до зібраного емулятора")
p.add_argument("--ca", help="кореневий сертифікат, якщо він не публічний")
p.add_argument("--seconds", type=int, default=30)
p.add_argument("--auto", action="store_true", help="не чекати на Enter")
args = p.parse_args()

BOLD, DIM, GREEN, RED, CYAN, OFF = "\033[1m", "\033[90m", "\033[32m", "\033[31m", "\033[36m", "\033[0m"
verify = ssl.create_default_context(cafile=args.ca) if args.ca else True
http = httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", verify=verify, timeout=60)
run = secrets.token_hex(3).upper()


def pause() -> None:
    if not args.auto:
        input(f"{DIM}Enter — далі{OFF}")
        print("\033[1A\033[2K", end="")  # remove the prompt line


def section(title: str) -> None:
    pause()
    print(f"\033[2J\033[H{BOLD}{title}{OFF}\n")


def login(email: str, password: str) -> dict:
    r = http.post("/auth/login", json={"email": email, "password": password})
    if r.status_code != 200:
        sys.exit(f"Вхід не вдався: {r.text}")
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def quiet(who: dict, method: str, path: str, body: dict | None = None, **params):
    """A preparatory call that is not shown."""
    r = http.request(method, path, json=body, headers=who, params=params)
    if r.status_code >= 400:
        sys.exit(f"{method} {path}: {r.status_code} {r.text}")
    return r.json() if r.content else None


def step(text: str, role: str, who: dict, method: str, path: str, body: dict | None = None,
         show: tuple = (), **params):
    """Show the request, send it after Enter and show the answer."""
    print(f"{CYAN}{text}{OFF}\n  {DIM}{role}:{OFF} {method} {path}"
          + (f" {json.dumps(body, ensure_ascii=False)}" if body else ""))
    pause()
    r = http.request(method, path, json=body, headers=who, params=params)
    data = r.json() if r.content else {}
    if r.status_code >= 400:
        print(f"  {RED}{r.status_code}{OFF} {data.get('error', {}).get('message', r.text)}\n")
        return data
    rows = data["items"] if isinstance(data, dict) and "items" in data else [data]
    print(f"  {GREEN}{r.status_code}{OFF}", end="")
    for i, row in enumerate(rows):
        shown = {k: row[k] for k in show if k in row}
        print(("" if i == 0 else "     ") + " " + json.dumps(shown, ensure_ascii=False))
    print()
    return data


def make_user(name: str, role: str, carrier: dict | None = None) -> dict:
    password, email = secrets.token_urlsafe(12), f"{name}-{run.lower()}@example.com"
    body = {"email": email, "password": password, "full_name": f"Демо {name}", "role": role}
    quiet(admin, "POST", "/admin/users", body | ({"carrier_id": carrier["id"]} if carrier else {}))
    return login(email, password)


admin = login(args.email, os.environ.get("PARCELPASS_PASSWORD") or getpass.getpass("Пароль адміністратора: "))
carriers = [quiet(admin, "POST", "/carriers", {"code": f"{c}{run}", "name": f"{n} {run}"})
            for c, n in (("A", "Альфа"), ("B", "Бета"))]
points = [quiet(admin, "POST", "/points", {"code": f"{c}{run}", "name": n, "kind": k, "address": n, "lat": la, "lon": lo})
          for c, n, k, la, lo in (("KH", "Харків", "branch", 49.99, 36.23), ("PO", "Полтава", "hub", 49.59, 34.55),
                                  ("KY", "Київ", "branch", 50.45, 30.52))]
sender, agent = make_user("sender", "customer"), make_user("agent", "claims_agent")
alfa, beta = make_user("alfa", "operator", carriers[0]), make_user("beta", "operator", carriers[1])
grace = next(s["value"] for s in quiet(admin, "GET", "/admin/settings") if s["key"] == "temp_grace_s")
quiet(admin, "PUT", "/admin/settings/temp_grace_s", {"value": 5})  # a short demo needs a short episode
seal, names = f"SEAL-{run}", {c["id"]: c["name"] for c in carriers}

try:
    section("1. Пломба та передача посилки")
    s = step("Відправник створює посилку", "Відправник", sender, "POST", "/shipments",
             {"recipient_name": "Демо Отримувач", "recipient_phone": "+380000000000",
              "origin_point_id": points[0]["id"], "destination_point_id": points[2]["id"],
              "description": "Лабораторний прилад", "weight_g": 1800, "declared_value": "5000.00",
              "shock_limit_g": 5, "temp_min_c": 2, "temp_max_c": 8}, ("id", "tracking_code", "status"))
    sid, pin = s["id"], s["delivery_pin"]
    device = quiet(admin, "POST", "/devices", {"serial": f"SIM-{run}"})
    quiet(admin, "POST", f"/devices/{device['id']}/bind", {"shipment_id": sid})
    config = quiet(admin, "PATCH", f"/devices/{device['id']}", {"temp_period_s": 10, "upload_period_s": 30})
    to_alfa = {"to_carrier_id": carriers[0]["id"], "point_id": points[0]["id"]}
    step("Спроба передати посилку без пломби", "Відправник", sender, "POST", f"/shipments/{sid}/handoffs", to_alfa)
    step("Оператор накладає пломбу", "Оператор Альфа", alfa, "POST", f"/shipments/{sid}/seals", {"code": seal},
         ("code", "status"))
    h = step("Відправник розпочинає передачу", "Відправник", sender, "POST", f"/shipments/{sid}/handoffs", to_alfa,
             ("id", "status"))
    step("Утримувач ще не змінився", "Відправник", sender, "GET", f"/shipments/{sid}", None,
         ("status", "current_carrier_id"))
    step("Оператор звіряє пломбу і приймає посилку", "Оператор Альфа", alfa, "POST", f"/handoffs/{h['id']}/accept",
         {"seal_code_observed": seal, "seal_intact": True}, ("id", "status", "seal_intact"))
    step("Тепер посилка в Альфи", "Відправник", sender, "GET", f"/shipments/{sid}", None,
         ("status", "current_carrier_id"))

    section("2. Виявлення порушень")
    print(f"{CYAN}Датчик у посилці працює {args.seconds} с і передає дані{OFF}")
    pause()
    sim = subprocess.Popen([args.sim, str(args.seconds), str(config["shock_report_g"]), "1",
                            str(config["config_version"])], stdout=subprocess.PIPE, text=True)
    for line in sim.stdout:
        batch = json.loads(line)
        r = http.post("/telemetry/batch", json=batch,
                      headers={"X-Device-Serial": device["serial"], "X-Device-Key": device["key"]})
        r.raise_for_status()
        kinds = ", ".join(e["kind"] for e in batch["events"]) or "немає"
        print(f"  події: {kinds}; вимірів температури: {len(batch['readings'])}; прийнято {r.json()['accepted']}")
    print()
    fields = ("id", "kind", "severity", "status", "peak_value", "responsible_carrier_id")
    found = step("Порушення, які знайшла система", "Фахівець", agent, "GET", "/violations", None, fields,
                 shipment_id=sid)["items"]
    print(f"  {DIM}перевізник {carriers[0]['id']} — Альфа, {carriers[1]['id']} — Бета{OFF}\n")
    h = quiet(alfa, "POST", f"/shipments/{sid}/handoffs", {"to_carrier_id": carriers[1]["id"], "point_id": points[1]["id"]})
    step("Бета приймає посилку, але номер пломби інший", "Оператор Бета", beta, "POST", f"/handoffs/{h['id']}/accept",
         {"seal_code_observed": "SEAL-XXXX", "seal_intact": True}, ("id", "status", "seal_code_observed"))
    found = step("Додалося порушення пломби", "Фахівець", agent, "GET", "/violations", None, fields,
                 shipment_id=sid)["items"]
    for v in found:
        quiet(agent, "POST", f"/violations/{v['id']}/review", {"confirm": True})
    print(f"  Фахівець розглянув і підтвердив порушення: {len(found)}\n")

    section("3. Вручення та претензія")
    observed = {"seal_code_observed": seal, "seal_intact": False}
    wrong = "000000" if pin != "000000" else "111111"
    step("Вручення з хибним PIN-кодом", "Оператор Бета", beta, "POST", f"/shipments/{sid}/deliver",
         {"pin": wrong} | observed)
    step("Вручення з правильним PIN-кодом", "Оператор Бета", beta, "POST", f"/shipments/{sid}/deliver",
         {"pin": pin} | observed, ("kind", "status"))
    claim = {"shipment_id": sid, "reason": "Прилад пошкоджено під час перевезення"}
    step("Претензія, більша за оголошену вартість", "Відправник", sender, "POST", "/claims",
         claim | {"amount_claimed": "9000.00"})
    c = step("Претензія в межах вартості", "Відправник", sender, "POST", "/claims", claim | {"amount_claimed": "4000.00"},
             ("id", "status", "amount_claimed"))
    cid = c["id"]
    step("Фахівець бере претензію в роботу", "Фахівець", agent, "POST", f"/claims/{cid}/take", None, ("id", "status"))
    for v in quiet(agent, "GET", "/violations", shipment_id=sid)["items"]:
        if v["status"] == "detected":
            quiet(agent, "POST", f"/violations/{v['id']}/review", {"confirm": True})
    ids = [v["id"] for v in quiet(agent, "GET", "/violations", shipment_id=sid)["items"]]
    quiet(agent, "PUT", f"/claims/{cid}/violations", {"violation_ids": ids})
    amount = step("Порушення додано як докази; система рекомендує суму", "Фахівець", agent, "GET", f"/claims/{cid}", None,
                  ("status", "amount_claimed", "recommended_amount"))["recommended_amount"]

    section("4. Чернетка акта та рішення")
    print(f"{CYAN}Система складає чернетку акта лише з підтверджених порушень{OFF}\n  {DIM}Фахівець:{OFF} POST /claims/{cid}/acts")
    pause()
    act = quiet(agent, "POST", f"/claims/{cid}/acts")
    print(f"  {GREEN}201{OFF} джерело: {act['source']}\n\n{act['body']}\n")
    step("Фахівець затверджує акт", "Фахівець", agent, "POST", f"/acts/{act['id']}/review", {"approve": True},
         ("id", "status"))
    step("Фахівець задовольняє претензію", "Фахівець", agent, "POST", f"/claims/{cid}/decision",
         {"approve": True, "amount_approved": amount, "note": "Підтверджено датчиком"},
         ("id", "status", "amount_approved"))

    section("5. Журнал посилки")
    journal = step("Усі дії записано в журнал", "Відправник", sender, "GET", f"/shipments/{sid}/journal", None,
                   ("seq", "action", "created_at"))
    print(f"  Ланцюг хешів: {GREEN + 'цілий' if journal['valid'] else RED + 'пошкоджено'}{OFF}\n")
finally:
    quiet(admin, "PUT", "/admin/settings/temp_grace_s", {"value": grace})
