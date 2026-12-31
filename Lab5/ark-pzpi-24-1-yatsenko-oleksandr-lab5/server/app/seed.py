"""Initial data.

Usage:
    python -m app.seed admin <email>
    python -m app.seed demo

Passwords are random and printed only once.
"""

import secrets
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import Carrier, HandoffPoint, PointKind, Role, User
from .security import hash_secret

CARRIERS = [("ALFA", "Альфа Експрес"), ("BETA", "Бета Логістик")]
POINTS = [
    (
        "KHA-01",
        "Відділення Харків-1",
        PointKind.branch,
        "Харків, демонстраційна адреса 1",
        49.9935,
        36.2304,
    ),
    (
        "POL-HUB",
        "Сортувальний центр Полтава",
        PointKind.hub,
        "Полтава, демонстраційна адреса 2",
        49.5883,
        34.5514,
    ),
    (
        "KYI-01",
        "Відділення Київ-1",
        PointKind.branch,
        "Київ, демонстраційна адреса 3",
        50.4501,
        30.5234,
    ),
]


def add_user(db, email: str, name: str, role: Role, carrier: Carrier | None = None) -> None:
    if db.scalar(select(User.id).where(User.email == email)):
        print(f"{email}: уже існує")
        return
    password = secrets.token_urlsafe(12)
    db.add(
        User(
            email=email,
            full_name=name,
            role=role,
            carrier_id=carrier.id if carrier else None,
            password_hash=hash_secret(password),
        )
    )
    print(f"{role.value:13} {email:28} {password}")


def main(argv: list[str]) -> int:
    with SessionLocal() as db:
        if len(argv) == 2 and argv[0] == "admin":
            add_user(db, argv[1].lower(), "Адміністратор", Role.admin)
        elif argv == ["demo"]:
            carriers = {}
            for code, name in CARRIERS:
                row = db.scalar(select(Carrier).where(Carrier.code == code)) or Carrier(
                    code=code, name=name
                )
                db.add(row)
                carriers[code] = row
            for code, name, kind, address, lat, lon in POINTS:
                if not db.scalar(select(HandoffPoint.id).where(HandoffPoint.code == code)):
                    db.add(
                        HandoffPoint(
                            code=code, name=name, kind=kind, address=address, lat=lat, lon=lon
                        )
                    )
            db.flush()
            add_user(db, "admin@example.com", "Демо Адміністратор", Role.admin)
            add_user(db, "dispatcher@example.com", "Демо Диспетчер", Role.dispatcher)
            add_user(db, "alfa@example.com", "Оператор Альфа", Role.operator, carriers["ALFA"])
            add_user(db, "beta@example.com", "Оператор Бета", Role.operator, carriers["BETA"])
            add_user(db, "claims@example.com", "Демо Фахівець із претензій", Role.claims_agent)
            add_user(db, "sender@example.com", "Демо Відправник", Role.customer)
        else:
            print(__doc__)
            return 2
        db.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
