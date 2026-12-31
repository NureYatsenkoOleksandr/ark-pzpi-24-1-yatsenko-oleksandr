import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.services import acts, llm

# --- Access ---


def test_login_and_lockout(world):
    def login(password):
        return world.client.post(
            "/api/v1/auth/login",
            json={"email": "Sender@example.com", "password": password},
        )

    token = login("correct-horse-1").json()["access_token"]
    assert (
        world.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()[
            "role"
        ]
        == "customer"
    )
    assert [login("wrong").status_code for _ in range(5)] == [401] * 5
    assert login("correct-horse-1").status_code == 429


def test_roles_and_isolation(world, make):
    s = make.shipment()
    world.stranger("GET", f"/shipments/{s['id']}", status=404)
    world.beta("GET", f"/shipments/{s['id']}", status=404)
    assert world.stranger("GET", "/shipments")["total"] == 0
    world.sender("GET", "/admin/users", status=403)
    world.dispatcher("GET", "/admin/settings", status=403)
    world.sender("POST", f"/shipments/{s['id']}/seals", {"code": "SEAL-1"}, 403)
    assert world.client.get("/api/v1/shipments").status_code == 401
    assert world.client.get(f"/api/v1/shipments/{s['id']}/stream").status_code == 401


def test_shipment_crud(world, make):
    s = make.shipment()
    assert world.sender("PATCH", f"/shipments/{s['id']}", {"weight_g": 2000})["weight_g"] == 2000
    world.sender("PATCH", f"/shipments/{s['id']}", {"temp_min_c": 9}, 422)
    world.sender("PATCH", f"/shipments/{s['id']}", {"weight_g": None}, 422)
    assert (
        world.sender("DELETE", f"/shipments/{s['id']}", reason="передумав")["status"] == "cancelled"
    )
    world.alfa("POST", f"/shipments/{s['id']}/seals", {"code": "SEAL-1"}, 409)


# --- Handoffs and the journal ---


def test_full_route(world, make):
    s, _ = make.moving()
    sid = s["id"]
    world.beta(
        "POST",
        f"/shipments/{sid}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        404,
    )
    h = world.alfa(
        "POST",
        f"/shipments/{sid}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        201,
    )
    world.alfa(
        "POST",
        f"/shipments/{sid}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        409,
    )
    world.alfa(
        "POST",
        f"/handoffs/{h['id']}/accept",
        {"seal_code_observed": "SEAL-1", "seal_intact": True},
        403,
    )
    world.beta("POST", f"/handoffs/{h['id']}/reject", {"reason": "немає місця"})
    h = world.alfa(
        "POST",
        f"/shipments/{sid}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        201,
    )
    world.beta(
        "POST", f"/handoffs/{h['id']}/accept", {"seal_code_observed": "seal-1", "seal_intact": True}
    )
    world.beta(
        "POST",
        f"/shipments/{sid}/deliver",
        {"pin": s["delivery_pin"], "seal_code_observed": "SEAL-1", "seal_intact": True},
    )
    p = world.sender("GET", f"/shipments/{sid}/passport")
    assert p["shipment"]["status"] == "delivered" and p["violations"] == []
    assert [h["status"] for h in p["handoffs"]] == ["accepted", "rejected", "accepted", "accepted"]
    j = world.sender("GET", f"/shipments/{sid}/journal")
    assert j["valid"] and [e["action"] for e in j["items"]] == [
        "created",
        "seal_applied",
        "handoff_initiated",
        "handoff_accepted",
        "handoff_initiated",
        "handoff_rejected",
        "handoff_initiated",
        "handoff_accepted",
        "delivered",
    ]
    route = world.sender("GET", f"/shipments/{sid}/route")["features"]
    assert [f["geometry"]["type"] for f in route] == ["Point"] * 3 + ["LineString"]


def test_seal_mismatch_blames_giving_side(world, make):
    s, _ = make.moving()
    h = world.alfa(
        "POST",
        f"/shipments/{s['id']}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        201,
    )
    world.beta(
        "POST",
        f"/handoffs/{h['id']}/accept",
        {"seal_code_observed": "OTHER-9", "seal_intact": True},
    )
    (v,) = world.dispatcher("GET", "/violations", shipment_id=s["id"])["items"]
    assert (v["kind"], v["severity"], v["responsible_carrier_id"]) == ("seal", "critical", world.A)
    world.beta(
        "POST",
        f"/shipments/{s['id']}/handoffs",
        {"to_carrier_id": world.A, "point_id": world.P[1]},
        409,
    )
    world.beta("POST", f"/shipments/{s['id']}/seals", {"code": "SEAL-2"}, 201)


def test_journal_is_append_only_and_detects_tampering(world, make, db):
    s, _ = make.moving()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE journal_entries SET action = 'x'"))
    db.rollback()
    owner_sql = [
        "ALTER TABLE journal_entries DISABLE TRIGGER journal_no_change",
        'UPDATE journal_entries SET payload = \'{"code": "FAKE"}\' WHERE seq = 2',
        "ALTER TABLE journal_entries ENABLE TRIGGER journal_no_change",
    ]
    for sql in owner_sql:
        db.execute(text(sql))
    db.commit()
    j = world.sender("GET", f"/shipments/{s['id']}/journal")
    assert (j["valid"], j["first_broken_seq"]) == (False, 2)


def test_pin_lockout(world, make):
    s, _ = make.moving()
    wrong = "000000" if s["delivery_pin"] != "000000" else "111111"
    body = {"seal_code_observed": "SEAL-1", "seal_intact": True}
    for _ in range(5):
        world.alfa("POST", f"/shipments/{s['id']}/deliver", body | {"pin": wrong}, 422)
    world.alfa("POST", f"/shipments/{s['id']}/deliver", body | {"pin": s["delivery_pin"]}, 423)
    world.dispatcher("POST", f"/shipments/{s['id']}/pin/unlock", status=204)
    world.alfa("POST", f"/shipments/{s['id']}/deliver", body | {"pin": s["delivery_pin"]})


def test_parallel_handoffs_create_one(world, make):
    s, _ = make.moving()

    def start(_):
        return world.client.post(
            f"/api/v1/shipments/{s['id']}/handoffs",
            headers=world.alfa.headers,
            json={"to_carrier_id": world.B, "point_id": world.P[1]},
        ).status_code

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(start, range(8))) == [201] + [409] * 7


# --- Telemetry ---


def test_batch_is_idempotent(world, make):
    _, d = make.moving()
    events = [{"seq": 1, "kind": "shock", "ts": int(time.time()), "peak_g": 6, "duration_ms": 8}]
    assert make.batch(d, events)["accepted"] == 1
    again = make.batch(d, events)
    assert (again["accepted"], again["duplicates"]) == (0, 1)
    assert (
        make.batch(d, events, log_id=8)["accepted"] == 1
    )  # a formatted buffer starts numbering again


def test_parallel_batches(world, make):
    s, d = make.moving()
    now = int(time.time())
    packs = [
        [
            {"seq": 10 * p + i + 1, "kind": "shock", "ts": now, "peak_g": 6, "duration_ms": 8}
            for i in range(10)
        ]
        for p in range(4)
    ] * 2
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda e: make.batch(d, e), packs))
    assert sum(r["accepted"] for r in results) == 40
    (v,) = world.sender("GET", "/violations", shipment_id=s["id"])["items"]
    assert v["event_count"] == 40


def test_device_auth(world, make):
    _, d = make.moving()
    make.batch(d, status=401, key="wrong")
    world.dispatcher("PATCH", f"/devices/{d['id']}", {"is_active": False})
    make.batch(d, status=401)


def test_late_data_blames_carrier_at_event_time(world, make, db):
    s, d = make.moving()
    now = make.backdate(db, s["id"], 7200)
    h = world.alfa(
        "POST",
        f"/shipments/{s['id']}/handoffs",
        {"to_carrier_id": world.B, "point_id": world.P[1]},
        201,
    )
    world.beta(
        "POST", f"/handoffs/{h['id']}/accept", {"seal_code_observed": "SEAL-1", "seal_intact": True}
    )
    make.batch(d, [{"seq": 1, "kind": "shock", "ts": now - 3600, "peak_g": 9, "duration_ms": 8}])
    (v,) = world.beta("GET", "/violations", shipment_id=s["id"])["items"]
    assert v["responsible_carrier_id"] == world.A


def test_events_before_binding_are_not_attached(world, make):
    s, d = make.moving()
    make.batch(
        d,
        [
            {
                "seq": 1,
                "kind": "shock",
                "ts": int(time.time()) - 86400,
                "peak_g": 9,
                "duration_ms": 8,
            }
        ],
    )
    assert world.sender("GET", f"/shipments/{s['id']}/events") == []


def test_unsynced_clock_is_marked(world, make):
    s, d = make.moving()
    make.batch(
        d, [{"seq": 1, "kind": "open", "ts": None}, {"seq": 2, "kind": "open", "ts": 4_000_000_000}]
    )
    assert [e["time_estimated"] for e in world.sender("GET", f"/shipments/{s['id']}/events")] == [
        True,
        True,
    ]


def test_temperature_episode_grows_out_of_order(world, make, db):
    s, d = make.moving()
    now = make.backdate(db, s["id"], 7200)

    def read(seq, seconds_ago, celsius):
        return {"seq": seq, "ts": now - seconds_ago, "celsius": celsius}

    make.batch(d, readings=[read(3, 600, 9), read(4, 300, 5)])
    assert world.sender("GET", "/violations")["total"] == 0
    make.batch(d, readings=[read(1, 1800, 9), read(2, 1200, 14)])
    (v,) = world.sender("GET", "/violations")["items"]
    assert (v["kind"], v["peak_value"], v["severity"], v["event_count"]) == (
        "temperature",
        14,
        "critical",
        3,
    )


def test_authorised_inspection_is_not_violation(world, make):
    s, d = make.moving()
    world.alfa("POST", f"/shipments/{s['id']}/seals/remove", {"basis": "Акт огляду № 17"})
    make.batch(d, [{"seq": 1, "kind": "open", "ts": int(time.time()) + 1}])
    assert world.sender("GET", "/violations")["total"] == 0
    assert (
        world.sender("GET", f"/shipments/{s['id']}/seals")[0]["removal_basis"] == "Акт огляду № 17"
    )


def test_reviewed_violation_reopens_only_when_worse(world, make, db):
    s, d = make.moving()
    now = make.backdate(db, s["id"], 3600)

    def shock(seq, seconds_ago, peak_g):
        return {
            "seq": seq,
            "kind": "shock",
            "ts": now - seconds_ago,
            "peak_g": peak_g,
            "duration_ms": 5,
        }

    make.batch(d, [shock(1, 500, 6)])
    (v,) = world.agent("GET", "/violations")["items"]
    world.agent(
        "POST",
        f"/violations/{v['id']}/review",
        {"confirm": False, "note": "падіння порожньої коробки"},
    )
    make.batch(d, [shock(2, 495, 6.5)])
    assert world.agent("GET", "/violations")["items"][0]["status"] == "dismissed"
    make.batch(d, [shock(3, 490, 15)])
    items = world.agent("GET", "/violations")["items"]
    assert [(i["status"], i["severity"]) for i in items] == [("detected", "critical")]


def test_config_is_delivered_once(world, make):
    _, d = make.moving()
    assert (
        world.dispatcher("GET", "/devices")["items"][0]["config_version"] == 2
    )  # binding changed the threshold
    config = make.batch(d)["config"]
    assert config["version"] == 2 and config["shock_report_g"] == 3.5
    assert make.batch(d, config_version=2)["config"] is None


# --- Claims and acts ---


def test_claim_flow(world, make, db):
    s, v, c = make.claim_with_violation(db)
    detail = world.sender("GET", f"/claims/{c['id']}")
    assert (
        detail["recommended_amount"] == "800.00"
    )  # critical: 100% of the value, but not above the claim
    world.agent(
        "POST",
        f"/claims/{c['id']}/decision",
        {"approve": True, "amount_approved": "900", "note": "так"},
        422,
    )
    done = world.agent(
        "POST",
        f"/claims/{c['id']}/decision",
        {"approve": True, "amount_approved": "750", "note": "Згода"},
    )
    assert (done["status"], done["amount_approved"]) == ("approved", "750.00")
    world.agent("POST", f"/violations/{v['id']}/review", {"confirm": False}, 409)
    world.stranger("GET", f"/claims/{c['id']}", status=404)


def test_claim_rules(world, make, db):
    s, d = make.moving()
    body = {"shipment_id": s["id"], "reason": "Посилку пошкоджено", "amount_claimed": "100"}
    world.sender("POST", "/claims", body, 409)
    world.alfa(
        "POST",
        f"/shipments/{s['id']}/deliver",
        {"pin": s["delivery_pin"], "seal_code_observed": "SEAL-1", "seal_intact": True},
    )
    world.sender("POST", "/claims", body | {"amount_claimed": "1000.01"}, 422)
    c = world.sender("POST", "/claims", body, 201)
    world.sender("POST", "/claims", body, 409)
    world.agent("POST", f"/claims/{c['id']}/take")
    world.agent(
        "POST",
        f"/claims/{c['id']}/decision",
        {"approve": True, "amount_approved": "50", "note": "Згода"},
        409,
    )
    world.sender("POST", f"/claims/{c['id']}/withdraw")
    db.execute(text("UPDATE shipments SET delivered_at = delivered_at - interval '15 days'"))
    db.commit()
    world.sender("POST", "/claims", body, 409)


def test_act_template_and_review(world, make, db):
    _, v, c = make.claim_with_violation(db)
    act = world.agent("POST", f"/claims/{c['id']}/acts", status=201)
    assert act["source"] == "template" and f"[V{v['id']}]" in act["body"]
    delivered = datetime.fromisoformat(world.agent("GET", "/shipments/1")["delivered_at"])
    assert f"{delivered.astimezone(UTC):%Y-%m-%d %H:%M:%S} UTC" == act["facts"]["вручено"]
    assert "Отримувач" not in act["body"] and "+380" not in str(act["facts"])
    done = world.agent(
        "POST",
        f"/acts/{act['id']}/review",
        {"approve": True, "body": act["body"] + "\nПеревірено."},
    )
    assert done["status"] == "approved"
    world.agent("POST", f"/acts/{act['id']}/review", {"approve": False}, 409)
    world.sender("GET", "/acts", status=403)


@pytest.mark.parametrize(
    "answer,source", [("good", "llm"), ("invented", "template"), ("down", "template")]
)
def test_act_llm(world, make, db, monkeypatch, answer, source):
    _, v, c = make.claim_with_violation(db)

    def fake(facts):
        if answer == "down":
            raise llm.LlmError("сервіс LLM недоступний")
        extra = " Збиток становить 99999 грн." if answer == "invented" else ""
        return f"Підтверджено порушення [V{v['id']}]: удар 13.0 g." + extra

    monkeypatch.setattr(acts.llm, "is_enabled", lambda: True)
    monkeypatch.setattr(acts.llm, "generate_act", fake)
    act = world.agent("POST", f"/claims/{c['id']}/acts", status=201)
    assert act["source"] == source and bool(act["fallback_reason"]) is (source == "template")


# --- Administration, statistics, archive ---


def test_admin_users(world):
    world.admin(
        "POST",
        "/admin/users",
        {
            "email": "op@example.com",
            "password": "long-password",
            "full_name": "Оп",
            "role": "operator",
        },
        422,
    )
    u = world.admin(
        "POST",
        "/admin/users",
        {
            "email": "op@example.com",
            "password": "long-password",
            "full_name": "Оп",
            "role": "operator",
            "carrier_id": world.A,
        },
        201,
    )
    assert (
        world.admin("PATCH", f"/admin/users/{u['id']}", {"role": "dispatcher"})["carrier_id"]
        is None
    )
    world.admin("PATCH", f"/admin/users/{world.admin.id}", {"is_active": False}, 409)
    world.admin("PATCH", f"/admin/users/{world.sender.id}", {"is_active": False})
    world.sender("GET", "/shipments", status=401)
    assert world.admin("GET", "/admin/audit", action="user.")["total"] == 3


def test_settings_change_detection(world, make):
    s, d = make.moving()
    world.admin("PUT", "/admin/settings/shock_critical_ratio", {"value": 1.2}, 422)
    world.admin("PUT", "/admin/settings/shock_major_ratio", {"value": 1.1}, 204)
    make.batch(
        d, [{"seq": 1, "kind": "shock", "ts": int(time.time()), "peak_g": 6, "duration_ms": 8}]
    )
    assert world.sender("GET", "/violations")["items"][0]["severity"] == "major"


def test_aggregates_and_monitoring(world, make, db):
    make.claim_with_violation(db)
    world.admin("POST", "/admin/jobs/run")
    today = datetime.now(UTC).date().isoformat()
    alfa, beta = world.dispatcher("GET", "/analytics/carriers", end=today)
    assert (alfa["accepted"], alfa["violations"], alfa["confirmed"], alfa["per_100_accepted"]) == (
        1,
        1,
        1,
        100.0,
    )
    assert (beta["accepted"], beta["per_100_accepted"]) == (0, None)
    (day,) = world.dispatcher("GET", "/analytics/daily")
    assert (day["kind"], day["max_peak"]) == ("shock", 13.0)
    assert world.admin("GET", "/admin/monitoring")["ingest_last_hour"]["accepted"] == 1


def test_low_battery_is_reported(world, make):
    _, d = make.moving()
    make.batch(d, battery_pct=12)
    (problem,) = world.admin("GET", "/admin/monitoring")["device_problems"]
    assert problem["issues"] == ["low_battery"]


def test_archive_keeps_passport_and_skips_open_claims(world, make, db):
    s, v, c = make.claim_with_violation(db)
    db.execute(
        text(
            "INSERT INTO temperature_readings (device_id, shipment_id, log_id, seq, measured_at,"
            " time_estimated, celsius) VALUES (1, 1, 1, 1, now() - interval '1 day', false, 5)"
        )
    )
    db.commit()
    world.admin("PUT", "/admin/settings/archive_after_days", {"value": 0}, 204)
    assert world.admin("POST", "/admin/jobs/run")["archived"] == 0
    world.agent("POST", f"/claims/{c['id']}/decision", {"approve": False, "note": "Відмова"})
    before = world.sender("GET", f"/shipments/{s['id']}/passport")
    assert world.admin("POST", "/admin/jobs/run")["archived"] == 1
    after = world.sender("GET", f"/shipments/{s['id']}/passport")
    assert after.pop("archive")["valid"] and before.pop("archive") is None
    assert after == before
    assert world.sender("GET", f"/shipments/{s['id']}/temperature")["total"] == 0
