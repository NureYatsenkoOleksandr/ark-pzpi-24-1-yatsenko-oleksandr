"""Digital parcel passport and the route for a map."""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    Carrier,
    Handoff,
    HandoffPoint,
    HandoffStatus,
    Seal,
    SensorEvent,
    Shipment,
    TemperatureReading,
    Violation,
)
from . import journal

Names = Mapping[int, str]
Points = Mapping[int, HandoffPoint]


def build(db: Session, shipment: Shipment) -> dict:
    """Collect everything known about the shipment into one JSON document."""
    points, carrier_names = _load_points(db), _load_carrier_names(db)
    return {
        "shipment": _shipment_section(shipment),
        "seals": [_seal_section(seal) for seal in shipment.seals],
        "handoffs": [_handoff_section(h, points, carrier_names) for h in shipment.handoffs],
        "sensor_summary": {
            "events": _event_summary(db, shipment.id),
            "temperature_hourly": _hourly_temperature(db, shipment.id),
        },
        "violations": [_violation_section(v, carrier_names) for v in shipment.violations],
        "journal": _journal_section(db, shipment.id),
    }


def route_geojson(db: Session, shipment: Shipment) -> dict:
    """Return points of accepted handoffs and a line between them as GeoJSON."""
    points, carrier_names = _load_points(db), _load_carrier_names(db)
    accepted = [h for h in shipment.handoffs if h.status is HandoffStatus.accepted]
    accepted.sort(key=lambda handoff: handoff.resolved_at)

    coordinates = [_coordinates(points[handoff.point_id]) for handoff in accepted]
    features = [
        _feature(
            "Point", position, {"order": order} | _handoff_section(handoff, points, carrier_names)
        )
        for order, (handoff, position) in enumerate(zip(accepted, coordinates, strict=True), 1)
    ]
    if len(coordinates) > 1:
        features.append(_feature("LineString", coordinates, {"kind": "route"}))
    return {"type": "FeatureCollection", "features": features}


def _load_points(db: Session) -> Points:
    return {point.id: point for point in db.scalars(select(HandoffPoint))}


def _load_carrier_names(db: Session) -> Names:
    return {carrier.id: carrier.name for carrier in db.scalars(select(Carrier))}


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _coordinates(point: HandoffPoint) -> list[float]:
    # GeoJSON requires longitude first.
    return [point.lon, point.lat]


def _feature(geometry_type: str, coordinates: list, properties: dict) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": geometry_type, "coordinates": coordinates},
        "properties": properties,
    }


def _shipment_section(shipment: Shipment) -> dict:
    return {
        "id": shipment.id,
        "tracking_code": shipment.tracking_code,
        "status": shipment.status.value,
        "description": shipment.description,
        "weight_g": shipment.weight_g,
        "declared_value": str(shipment.declared_value),
        "limits": {
            "shock_g": shipment.shock_limit_g,
            "temp_min_c": shipment.temp_min_c,
            "temp_max_c": shipment.temp_max_c,
        },
        "created_at": _iso(shipment.created_at),
        "delivered_at": _iso(shipment.delivered_at),
    }


def _seal_section(seal: Seal) -> dict:
    return {
        "code": seal.code,
        "status": seal.status.value,
        "applied_at": _iso(seal.applied_at),
        "removed_at": _iso(seal.removed_at),
        "removal_basis": seal.removal_basis,
    }


def _handoff_section(handoff: Handoff, points: Points, carrier_names: Names) -> dict:
    point = points[handoff.point_id]
    return {
        "id": handoff.id,
        "kind": handoff.kind.value,
        "status": handoff.status.value,
        "from": carrier_names.get(handoff.from_carrier_id, "відправник"),
        "to": carrier_names.get(handoff.to_carrier_id, "отримувач"),
        "point": {"code": point.code, "name": point.name, "lat": point.lat, "lon": point.lon},
        "initiated_at": _iso(handoff.initiated_at),
        "resolved_at": _iso(handoff.resolved_at),
        "seal_code_observed": handoff.seal_code_observed,
        "seal_intact": handoff.seal_intact,
        "note": handoff.note,
    }


def _violation_section(violation: Violation, carrier_names: Names) -> dict:
    return {
        "id": violation.id,
        "kind": violation.kind.value,
        "severity": violation.severity.value,
        "status": violation.status.value,
        "started_at": _iso(violation.started_at),
        "ended_at": _iso(violation.ended_at),
        "peak": violation.peak_value,
        "limit": violation.limit_value,
        "events": violation.event_count,
        "responsible": carrier_names.get(violation.responsible_carrier_id, "відправник"),
    }


def _event_summary(db: Session, shipment_id: int) -> dict:
    rows = db.execute(
        select(SensorEvent.kind, func.count(), func.max(SensorEvent.peak_g))
        .where(SensorEvent.shipment_id == shipment_id)
        .group_by(SensorEvent.kind)
    )
    return {kind.value: {"count": count, "max_g": max_g} for kind, count, max_g in rows}


def _hourly_temperature(db: Session, shipment_id: int) -> list[dict]:
    hour = func.date_trunc("hour", TemperatureReading.measured_at)
    celsius = TemperatureReading.celsius
    rows = db.execute(
        select(hour, func.min(celsius), func.avg(celsius), func.max(celsius), func.count())
        .where(TemperatureReading.shipment_id == shipment_id)
        .group_by(hour)
        .order_by(hour)
    )
    return [
        {
            "hour": _iso(started_at),
            "min": lowest,
            "avg": round(average, 2),
            "max": highest,
            "count": count,
        }
        for started_at, lowest, average, highest, count in rows
    ]


def _journal_section(db: Session, shipment_id: int) -> dict:
    entries = journal.entries(db, shipment_id)
    return {
        "entries": len(entries),
        "first_broken_seq": journal.first_broken_seq(entries),
        "head_hash": entries[-1].hash if entries else None,
    }
