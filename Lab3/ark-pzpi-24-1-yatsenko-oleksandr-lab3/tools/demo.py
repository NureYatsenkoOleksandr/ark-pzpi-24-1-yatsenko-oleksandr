"""End-to-end demo: creates data through the API, replays a sensor signal, gets to the act.

    python tools/demo.py https://localhost admin@example.com --sim firmware/build/sim [--ca root.crt] [--seconds 90]

The administrator password is read from the console or from PARCELPASS_PASSWORD.
"""
import argparse
import getpass
import json
import os
import secrets
import ssl
import subprocess
import sys
from datetime import datetime

import httpx

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("url")
p.add_argument("email")
p.add_argument("--sim", required=True, help="шлях до зібраного емулятора")
p.add_argument("--ca", help="кореневий сертифікат, якщо він не публічний")
p.add_argument("--seconds", type=int, default=90)
args = p.parse_args()
# The Windows console may use another encoding.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

http = httpx.Client(base_url=args.url.rstrip("/") + "/api/v1", timeout=90,
                    verify=ssl.create_default_context(cafile=args.ca) if args.ca else True)
run = secrets.token_hex(3).upper()


def say(text: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {text}", flush=True)


def call(token, method, path, body=None, **params):
    r = http.request(method, path, json=body, params=params, headers={"Authorization": f"Bearer {token}"})
    if r.is_error:
        sys.exit(f"{method} {path}: {r.status_code} {r.text}")
    return r.json() if r.content else None


def login(email, password):
    r = http.post("/auth/login", json={"email": email, "password": password})
    if r.is_error:
        sys.exit(f"Вхід не вдався: {r.text}")
    return r.json()["access_token"]


admin = login(args.email, os.environ.get("PARCELPASS_PASSWORD") or getpass.getpass("Пароль адміністратора: "))
say("Вхід адміністратора виконано")

carriers = [call(admin, "POST", "/carriers", {"code": f"{n}-{run}", "name": f"{t} {run}"})
            for n, t in (("ALFA", "Альфа Експрес"), ("BETA", "Бета Логістик"))]
points = [call(admin, "POST", "/points", {"code": f"{c}-{run}", "name": n, "kind": k, "address": "демо",
                                         "lat": lat, "lon": lon})
          for c, n, k, lat, lon in (("KHA", "Харків", "branch", 49.99, 36.23), ("POL", "Полтава", "hub", 49.59, 34.55),
                                    ("KYI", "Київ", "branch", 50.45, 30.52))]


def user(name, role, carrier=None):
    password, email = secrets.token_urlsafe(12), f"{name}-{run.lower()}@example.com"
    body = {"email": email, "password": password, "full_name": f"Демо {name}", "role": role}
    call(admin, "POST", "/admin/users", body | ({"carrier_id": carrier["id"]} if carrier else {}))
    return login(email, password)


sender, agent = user("sender", "customer"), user("agent", "claims_agent")
alfa, beta = user("alfa", "operator", carriers[0]), user("beta", "operator", carriers[1])
say("Створено перевізників, точки та користувачів")

# The minimum duration of overheating is reduced for a short demo and restored afterwards.
grace = next(s["value"] for s in call(admin, "GET", "/admin/settings") if s["key"] == "temp_grace_s")
call(admin, "PUT", "/admin/settings/temp_grace_s", {"value": 10})
try:
    s = call(sender, "POST", "/shipments", {
        "recipient_name": "Демо Отримувач", "recipient_phone": "+380000000000", "origin_point_id": points[0]["id"],
        "destination_point_id": points[2]["id"], "description": "Лабораторний прилад", "weight_g": 1800,
        "declared_value": "5000.00", "shock_limit_g": 5, "temp_min_c": 2, "temp_max_c": 8})
    sid, seal = s["id"], f"SEAL-{run}"
    say(f"Відправлення {s['tracking_code']} створено")
    device = call(admin, "POST", "/devices", {"serial": f"SIM-{run}"})
    call(admin, "POST", f"/devices/{device['id']}/bind", {"shipment_id": sid})
    config = call(admin, "PATCH", f"/devices/{device['id']}", {"temp_period_s": 10, "upload_period_s": 30})
    call(alfa, "POST", f"/shipments/{sid}/seals", {"code": seal})
    h = call(sender, "POST", f"/shipments/{sid}/handoffs", {"to_carrier_id": carriers[0]["id"],
                                                            "point_id": points[0]["id"]})
    call(alfa, "POST", f"/handoffs/{h['id']}/accept", {"seal_code_observed": seal, "seal_intact": True})
    say("Датчик прив'язано, посилку опломбовано й передано перевізнику Альфа")

    say(f"Датчик працює {args.seconds} с (між 30 % і 60 % часу зв'язку немає)")
    sim = subprocess.Popen([args.sim, str(args.seconds), str(config["shock_report_g"]), "1",
                            str(config["config_version"])], stdout=subprocess.PIPE, text=True)
    moved = False
    started = datetime.now()
    for line in sim.stdout:
        batch = json.loads(line)
        r = http.post("/telemetry/batch", json=batch,
                      headers={"X-Device-Serial": device["serial"], "X-Device-Key": device["key"]})
        r.raise_for_status()
        kinds = ", ".join(e["kind"] for e in batch["events"]) or "—"
        say(f"  пакет: події [{kinds}], вимірів {len(batch['readings'])}, заряд {batch['battery_pct']} % -> {r.text}")
        if not moved and (datetime.now() - started).total_seconds() > args.seconds * 0.55:
            h = call(alfa, "POST", f"/shipments/{sid}/handoffs", {"to_carrier_id": carriers[1]["id"],
                                                                  "point_id": points[1]["id"]})
            call(beta, "POST", f"/handoffs/{h['id']}/accept", {"seal_code_observed": seal, "seal_intact": True})
            moved = True
            say("  Альфа передала посилку перевізнику Бета в Полтаві")
    if sim.wait() != 0:
        sys.exit("Емулятор завершився з помилкою")

    call(beta, "POST", f"/shipments/{sid}/deliver", {"pin": s["delivery_pin"], "seal_code_observed": seal,
                                                     "seal_intact": False, "note": "Сліди розкривання"})
    say("Посилку вручено за PIN; пломба пошкоджена")
    names = {c["id"]: c["name"] for c in carriers}
    found = call(agent, "GET", "/violations", shipment_id=sid)["items"]
    for v in sorted(found, key=lambda v: v["started_at"]):
        say(f"  порушення №{v['id']}: {v['kind']}, {v['severity']}, пік {v['peak_value']}, "
            f"відповідальний: {names.get(v['responsible_carrier_id'], 'відправник')}")
        call(agent, "POST", f"/violations/{v['id']}/review", {"confirm": True})

    c = call(sender, "POST", "/claims", {"shipment_id": sid, "reason": "Прилад пошкоджено під час перевезення",
                                         "amount_claimed": "4000.00"})
    call(agent, "POST", f"/claims/{c['id']}/take")
    call(agent, "PUT", f"/claims/{c['id']}/violations", {"violation_ids": [v["id"] for v in found]})
    amount = call(agent, "GET", f"/claims/{c['id']}")["recommended_amount"]
    act = call(agent, "POST", f"/claims/{c['id']}/acts")
    say(f"Чернетка акта (джерело: {act['source']}; {act['fallback_reason'] or 'перевірку пройдено'}):\n\n{act['body']}\n")
    call(agent, "POST", f"/acts/{act['id']}/review", {"approve": True})
    done = call(agent, "POST", f"/claims/{c['id']}/decision", {"approve": True, "amount_approved": amount,
                                                              "note": "Порушення підтверджено датчиком"})
    say(f"Претензію №{c['id']} задоволено на {done['amount_approved']} грн")
    journal = call(sender, "GET", f"/shipments/{sid}/journal")
    say(f"Журнал: {len(journal['items'])} записів, ланцюг хешів {'цілий' if journal['valid'] else 'ПОШКОДЖЕНО'}")
    say(f"Пакетні завдання: {call(admin, 'POST', '/admin/jobs/run')}")
    for row in call(admin, "GET", "/analytics/carriers"):
        if row["carrier_id"] in names:
            say(f"  {row['carrier']}: прийнято {row['accepted']}, порушень {row['violations']}, "
                f"критичних {row['critical']}")
finally:
    call(admin, "PUT", "/admin/settings/temp_grace_s", {"value": grace})
