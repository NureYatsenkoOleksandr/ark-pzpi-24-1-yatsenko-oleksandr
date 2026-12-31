"""Integration tests use a real PostgreSQL database (parcelpass_test by default)."""

import os

URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://parcelpass:parcelpass@localhost:5432/parcelpass_test"
)
if not URL.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise SystemExit("Назва тестової бази має закінчуватися на _test: тести очищують усі таблиці")
os.environ.update(
    DATABASE_URL=URL,
    JWT_SECRET="test-secret-test-secret-test-secret!",
    JOBS_ENABLED="false",
    LLM_BASE_URL="",
    LLM_MODEL="",
)

import time

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import SessionLocal, engine
from app.main import app
from app.models import Base, Carrier, HandoffPoint, PointKind, Role, User
from app.security import create_token, hash_secret

PASSWORD = "correct-horse-1"
_HASH = hash_secret(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def schema():
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean():
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {', '.join(Base.metadata.tables)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class Api:
    """HTTP client that acts on behalf of one user and checks the status code."""

    def __init__(self, client, user_id):
        self.client, self.id = client, user_id
        self.headers = {"Authorization": f"Bearer {create_token(user_id)}"}

    def __call__(self, method, path, body=None, status=200, **params):
        r = self.client.request(
            method, "/api/v1" + path, json=body, params=params, headers=self.headers
        )
        assert r.status_code == status, f"{method} {path}: {r.status_code} {r.text}"
        return r.json() if r.content else None


class World:
    pass


@pytest.fixture
def world(db):
    """Two carriers, three points and one user for each role."""
    world = World()
    world.client = TestClient(app)
    carriers = [Carrier(code="ALFA", name="Альфа"), Carrier(code="BETA", name="Бета")]
    points = [
        HandoffPoint(
            code=f"P{i}", name=f"Точка {i}", kind=PointKind.hub, address="-", lat=50 + i, lon=30 + i
        )
        for i in range(3)
    ]
    db.add_all(carriers + points)
    db.flush()
    users = {
        "admin": (Role.admin, None),
        "dispatcher": (Role.dispatcher, None),
        "agent": (Role.claims_agent, None),
        "sender": (Role.customer, None),
        "stranger": (Role.customer, None),
        "alfa": (Role.operator, carriers[0].id),
        "beta": (Role.operator, carriers[1].id),
    }
    for name, (role, carrier_id) in users.items():
        user = User(
            email=f"{name}@example.com",
            full_name=name,
            role=role,
            carrier_id=carrier_id,
            password_hash=_HASH,
        )
        db.add(user)
        db.flush()
        setattr(world, name, Api(world.client, user.id))
    db.commit()
    world.A, world.B = (c.id for c in carriers)
    world.P = [p.id for p in points]
    return world


@pytest.fixture
def make(world):
    """Prepares shipments in the required state and sensors bound to them."""

    class Make:
        def shipment(self, **over):
            return world.sender(
                "POST",
                "/shipments",
                {
                    "recipient_name": "Отримувач",
                    "recipient_phone": "+380501112233",
                    "origin_point_id": world.P[0],
                    "destination_point_id": world.P[2],
                    "description": "Прилад",
                    "weight_g": 1500,
                    "declared_value": "1000.00",
                    "shock_limit_g": 5,
                    "temp_min_c": 2,
                    "temp_max_c": 8,
                }
                | over,
                201,
            )

        def device(self, shipment_id, serial="PP-0001"):
            d = world.dispatcher("POST", "/devices", {"serial": serial}, 201)
            world.dispatcher("POST", f"/devices/{d['id']}/bind", {"shipment_id": shipment_id}, 201)
            return d

        def moving(self, code="SEAL-1", **over):
            s = self.shipment(**over)
            d = self.device(s["id"])
            world.alfa("POST", f"/shipments/{s['id']}/seals", {"code": code}, 201)
            h = world.sender(
                "POST",
                f"/shipments/{s['id']}/handoffs",
                {"to_carrier_id": world.A, "point_id": world.P[0]},
                201,
            )
            world.alfa(
                "POST",
                f"/handoffs/{h['id']}/accept",
                {"seal_code_observed": code, "seal_intact": True},
            )
            return s, d

        def batch(self, device, events=(), readings=(), status=200, key=None, **over):
            body = {
                "log_id": 7,
                "firmware": "1.0.0",
                "config_version": 1,
                "battery_pct": 80,
                "events": list(events),
                "readings": list(readings),
            } | over
            r = world.client.post(
                "/api/v1/telemetry/batch",
                json=body,
                headers={"X-Device-Serial": device["serial"], "X-Device-Key": key or device["key"]},
            )
            assert r.status_code == status, r.text
            return r.json()

        def backdate(self, db, shipment_id, seconds):
            """Move the shipment history into the past, so that older events belong to it."""
            columns_by_table = {
                "device_bindings": ["bound_at"],
                "seals": ["applied_at"],
                "handoffs": ["initiated_at", "resolved_at"],
            }
            shift = "- make_interval(secs => :seconds)"
            for table, columns in columns_by_table.items():
                assignments = ", ".join(f"{column} = {column} {shift}" for column in columns)
                db.execute(
                    text(f"UPDATE {table} SET {assignments} WHERE shipment_id = :shipment_id"),
                    {"seconds": seconds, "shipment_id": shipment_id},
                )
            db.commit()
            return int(time.time())

        def claim_with_violation(self, db, peak=13.0):
            s, d = self.moving()
            now = self.backdate(db, s["id"], 3600)
            self.batch(
                d, [{"seq": 1, "kind": "shock", "ts": now - 100, "peak_g": peak, "duration_ms": 9}]
            )
            world.alfa(
                "POST",
                f"/shipments/{s['id']}/deliver",
                {"pin": s["delivery_pin"], "seal_code_observed": "SEAL-1", "seal_intact": True},
            )
            v = world.agent("GET", "/violations", shipment_id=s["id"])["items"][0]
            world.agent("POST", f"/violations/{v['id']}/review", {"confirm": True})
            c = world.sender(
                "POST",
                "/claims",
                {
                    "shipment_id": s["id"],
                    "reason": "Корпус приладу розбито",
                    "amount_claimed": "800.00",
                },
                201,
            )
            world.agent("POST", f"/claims/{c['id']}/take")
            world.agent("PUT", f"/claims/{c['id']}/violations", {"violation_ids": [v["id"]]})
            return s, v, c

    return Make()
