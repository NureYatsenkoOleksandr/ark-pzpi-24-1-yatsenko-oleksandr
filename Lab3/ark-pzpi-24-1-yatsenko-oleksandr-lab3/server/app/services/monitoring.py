"""System state for the administrator."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Device,
    DeviceBinding,
    Shipment,
    TelemetryBatch,
    User,
    Violation,
    ViolationStatus,
    utcnow,
)
from . import settings

INGEST_WINDOW = timedelta(hours=1)


def overview(db: Session) -> dict:
    now = utcnow()
    max_silence = timedelta(minutes=settings.get_all(db)["device_offline_min"])
    return {
        "users_active": db.scalar(select(func.count()).where(User.is_active)),
        "shipments": _shipments_by_status(db),
        "violations_to_review": db.scalar(
            select(func.count()).where(Violation.status == ViolationStatus.detected)
        ),
        "ingest_last_hour": _ingest_totals(db, now - INGEST_WINDOW),
        "device_problems": _device_problems(db, now - max_silence),
    }


def _shipments_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(Shipment.status, func.count()).group_by(Shipment.status))
    return {status.value: count for status, count in rows}


def _ingest_totals(db: Session, since: datetime) -> dict[str, int]:
    batches, accepted, duplicates = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(TelemetryBatch.accepted), 0),
            func.coalesce(func.sum(TelemetryBatch.duplicates), 0),
        ).where(TelemetryBatch.received_at > since)
    ).one()
    return {"batches": batches, "accepted": int(accepted), "duplicates": int(duplicates)}


def _device_problems(db: Session, silent_before: datetime) -> list[dict]:
    """List devices in use that are silent or have a low battery."""
    is_bound = (DeviceBinding.device_id == Device.id) & DeviceBinding.unbound_at.is_(None)
    rows = db.execute(select(Device, DeviceBinding.shipment_id).join(DeviceBinding, is_bound))
    problems = []
    for device, shipment_id in rows:
        issues = _device_issues(device, silent_before)
        if issues:
            problems.append(
                {
                    "device_id": device.id,
                    "serial": device.serial,
                    "shipment_id": shipment_id,
                    "issues": issues,
                    "battery_pct": device.battery_pct,
                    "last_seen_at": device.last_seen_at,
                }
            )
    return problems


def _device_issues(device: Device, silent_before: datetime) -> list[str]:
    issues = []
    if device.last_seen_at is None or device.last_seen_at < silent_before:
        issues.append("offline")
    if device.battery_pct is not None and device.battery_pct <= device.low_battery_pct:
        issues.append("low_battery")
    return issues
