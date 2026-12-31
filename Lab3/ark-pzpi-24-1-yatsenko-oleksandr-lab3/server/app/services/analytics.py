"""Violation statistics: batch recalculation and queries for reports."""

from datetime import date

from sqlalchemy import Date, Subquery, case, cast, delete, func, insert, select
from sqlalchemy.orm import Session

from ..models import (
    Carrier,
    Handoff,
    HandoffStatus,
    Severity,
    Violation,
    ViolationDaily,
    ViolationStatus,
)


def refresh_daily(db: Session) -> int:
    """Recalculate all daily totals in one transaction. Dismissed violations are excluded."""
    day = _utc_date(Violation.started_at)
    keys = (day, Violation.responsible_carrier_id, Violation.kind, Violation.severity)
    confirmed = func.count().filter(Violation.status == ViolationStatus.confirmed)
    totals = (
        select(*keys, func.count(), confirmed, func.max(Violation.peak_value))
        .where(Violation.status != ViolationStatus.dismissed)
        .group_by(*keys)
    )
    columns = ["day", "carrier_id", "kind", "severity", "total", "confirmed", "max_peak"]
    db.execute(delete(ViolationDaily))
    inserted = db.scalars(
        insert(ViolationDaily).from_select(columns, totals).returning(ViolationDaily.id)
    ).all()
    db.flush()
    return len(inserted)


def by_carrier(db: Session, start: date, end: date) -> list[dict]:
    """Violations of each carrier and their rate per 100 accepted parcels."""
    accepted = _accepted_by_carrier(start, end)
    violations = _violations_by_carrier(start, end)
    rows = db.execute(
        select(
            Carrier.id,
            Carrier.name,
            func.coalesce(accepted.c.count, 0).label("accepted"),
            func.coalesce(violations.c.total, 0).label("total"),
            func.coalesce(violations.c.confirmed, 0).label("confirmed"),
            func.coalesce(violations.c.critical, 0).label("critical"),
        )
        .outerjoin(accepted, accepted.c.carrier_id == Carrier.id)
        .outerjoin(violations, violations.c.carrier_id == Carrier.id)
        .order_by(Carrier.name)
    )
    return [
        {
            "carrier_id": row.id,
            "carrier": row.name,
            "accepted": row.accepted,
            "violations": int(row.total),
            "confirmed": int(row.confirmed),
            "critical": int(row.critical),
            "per_100_accepted": _rate_per_100(int(row.total), row.accepted),
        }
        for row in rows
    ]


def daily(db: Session, start: date, end: date) -> list[dict]:
    """Violations by day and kind."""
    rows = db.execute(
        select(
            ViolationDaily.day,
            ViolationDaily.kind,
            func.sum(ViolationDaily.total).label("total"),
            func.sum(ViolationDaily.confirmed).label("confirmed"),
            func.max(ViolationDaily.max_peak).label("max_peak"),
        )
        .where(ViolationDaily.day.between(start, end))
        .group_by(ViolationDaily.day, ViolationDaily.kind)
        .order_by(ViolationDaily.day, ViolationDaily.kind)
    )
    return [
        {
            "day": row.day.isoformat(),
            "kind": row.kind.value,
            "total": int(row.total),
            "confirmed": int(row.confirmed),
            "max_peak": row.max_peak,
        }
        for row in rows
    ]


def _utc_date(column):
    return cast(func.timezone("UTC", column), Date)


def _rate_per_100(violations: int, accepted: int) -> float | None:
    return round(100 * violations / accepted, 1) if accepted else None


def _accepted_by_carrier(start: date, end: date) -> Subquery:
    return (
        select(Handoff.to_carrier_id.label("carrier_id"), func.count().label("count"))
        .where(
            Handoff.status == HandoffStatus.accepted,
            Handoff.to_carrier_id.is_not(None),
            _utc_date(Handoff.resolved_at).between(start, end),
        )
        .group_by(Handoff.to_carrier_id)
        .subquery()
    )


def _violations_by_carrier(start: date, end: date) -> Subquery:
    is_critical = ViolationDaily.severity == Severity.critical
    return (
        select(
            ViolationDaily.carrier_id,
            func.sum(ViolationDaily.total).label("total"),
            func.sum(ViolationDaily.confirmed).label("confirmed"),
            func.sum(case((is_critical, ViolationDaily.total), else_=0)).label("critical"),
        )
        .where(ViolationDaily.day.between(start, end))
        .group_by(ViolationDaily.carrier_id)
        .subquery()
    )
