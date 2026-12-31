"""Receiving batches from ESP32: idempotent storage, binding by event time, analysis."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import Device, DeviceBinding, SensorEvent, TelemetryBatch, TemperatureReading, utcnow
from ..schemas import BatchIn
from . import devices, violations

CLOCK_SKEW = timedelta(minutes=5)
MAX_EVENT_AGE = timedelta(days=60)


def ingest(db: Session, device: Device, batch: BatchIn) -> dict:
    """Store a batch and update violations. Sending the same batch again is safe."""
    now = utcnow()
    bindings = db.scalars(select(DeviceBinding).where(DeviceBinding.device_id == device.id)).all()
    # None in the result means that a record does not belong to any shipment.
    stored_shipments = [
        *_insert_new(db, SensorEvent, _event_rows(device, batch, bindings, now)),
        *_insert_new(db, TemperatureReading, _reading_rows(device, batch, bindings, now)),
    ]
    accepted = len(stored_shipments)
    duplicates = len(batch.events) + len(batch.readings) - accepted

    _update_device_state(device, batch, now)
    db.add(
        TelemetryBatch(
            device_id=device.id, received_at=now, accepted=accepted, duplicates=duplicates
        )
    )
    db.flush()
    # A fixed lock order prevents deadlocks between parallel batches.
    for shipment_id in sorted({s for s in stored_shipments if s is not None}):
        violations.rebuild(db, shipment_id)

    config_changed = batch.config_version != device.config_version
    return {
        "accepted": accepted,
        "duplicates": duplicates,
        "server_time": int(now.timestamp()),
        "config": devices.config_of(device) if config_changed else None,
    }


def shipment_events(
    db: Session, shipment_id: int, after_id: int = 0, limit: int = 500
) -> list[SensorEvent]:
    query = (
        select(SensorEvent)
        .where(SensorEvent.shipment_id == shipment_id, SensorEvent.id > after_id)
        .order_by(SensorEvent.id)
        .limit(limit)
    )
    return list(db.scalars(query))


def _event_rows(
    device: Device, batch: BatchIn, bindings: Sequence[DeviceBinding], now: datetime
) -> list[dict]:
    rows = []
    for event in batch.events:
        occurred_at, estimated = _event_time(event.ts, now)
        rows.append(
            {
                "device_id": device.id,
                "log_id": batch.log_id,
                "seq": event.seq,
                "shipment_id": _shipment_at(bindings, occurred_at),
                "kind": event.kind,
                "occurred_at": occurred_at,
                "time_estimated": estimated,
                "peak_g": event.peak_g,
                "duration_ms": event.duration_ms,
            }
        )
    return rows


def _reading_rows(
    device: Device, batch: BatchIn, bindings: Sequence[DeviceBinding], now: datetime
) -> list[dict]:
    rows = []
    for reading in batch.readings:
        measured_at, estimated = _event_time(reading.ts, now)
        rows.append(
            {
                "device_id": device.id,
                "log_id": batch.log_id,
                "seq": reading.seq,
                "shipment_id": _shipment_at(bindings, measured_at),
                "measured_at": measured_at,
                "time_estimated": estimated,
                "celsius": reading.celsius,
            }
        )
    return rows


def _insert_new(
    db: Session, model: type[SensorEvent | TemperatureReading], rows: list[dict]
) -> list[int | None]:
    """Insert rows that are not stored yet and return their shipment ids."""
    if not rows:
        return []
    statement = (
        insert(model)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["device_id", "log_id", "seq"])
        .returning(model.shipment_id)
    )
    return list(db.scalars(statement))


def _event_time(timestamp: int | None, now: datetime) -> tuple[datetime, bool]:
    """Return the event time and whether it is estimated.

    Without a plausible device time the time of receipt is used.
    """
    if timestamp is not None:
        moment = datetime.fromtimestamp(timestamp, UTC)
        if now - MAX_EVENT_AGE <= moment <= now + CLOCK_SKEW:
            return moment, False
    return now, True


def _shipment_at(bindings: Sequence[DeviceBinding], moment: datetime) -> int | None:
    for binding in bindings:
        # Device time has one-second precision, so fractions of the start time are dropped.
        started_at = binding.bound_at.replace(microsecond=0)
        if started_at <= moment and (binding.unbound_at is None or moment < binding.unbound_at):
            return binding.shipment_id
    return None


def _update_device_state(device: Device, batch: BatchIn, now: datetime) -> None:
    device.last_seen_at = now
    device.battery_pct = batch.battery_pct
    device.firmware = batch.firmware
    device.applied_config_version = batch.config_version
