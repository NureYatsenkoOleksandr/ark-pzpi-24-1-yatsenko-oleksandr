"""Archive of delivered shipments: the passport is kept, raw readings are deleted."""

import hashlib
import json
from datetime import timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from ..models import (
    Claim,
    RouteArchive,
    Shipment,
    ShipmentStatus,
    TemperatureReading,
    utcnow,
)
from . import passport, settings
from .claims import OPEN_STATUSES
from .shipments import lock_shipment


def get_passport(db: Session, shipment: Shipment) -> dict:
    """Return the archived passport if there is one, otherwise build the current one."""
    archive = db.get(RouteArchive, shipment.id)
    if archive is None:
        return passport.build(db, shipment) | {"archive": None}
    archive_info = {
        "archived_at": archive.archived_at.isoformat(),
        "sha256": archive.sha256,
        "valid": digest(archive.passport) == archive.sha256,
    }
    return archive.passport | {"archive": archive_info}


def archive_old(db: Session) -> int:
    """Archive old delivered shipments, each in its own transaction, and count them."""
    shipment_ids = _find_ready(db)
    for shipment_id in shipment_ids:
        _archive_one(db, shipment_id)
        db.commit()
    return len(shipment_ids)


def digest(document: dict) -> str:
    encoded = json.dumps(document, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _find_ready(db: Session) -> list[int]:
    """Find shipments that are old enough and have no open claim."""
    delivered_before = utcnow() - timedelta(days=settings.get_all(db)["archive_after_days"])
    has_open_claim = exists().where(
        Claim.shipment_id == Shipment.id, Claim.status.in_(OPEN_STATUSES)
    )
    query = select(Shipment.id).where(
        Shipment.status == ShipmentStatus.delivered,
        Shipment.archived_at.is_(None),
        Shipment.delivered_at < delivered_before,
        ~has_open_claim,
    )
    return list(db.scalars(query))


def _archive_one(db: Session, shipment_id: int) -> None:
    shipment = lock_shipment(db, shipment_id)
    document = passport.build(db, shipment)
    db.add(RouteArchive(shipment_id=shipment_id, sha256=digest(document), passport=document))
    shipment.archived_at = utcnow()
    db.execute(delete(TemperatureReading).where(TemperatureReading.shipment_id == shipment_id))
