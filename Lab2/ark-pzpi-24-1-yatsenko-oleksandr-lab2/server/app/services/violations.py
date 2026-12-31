"""Keeping stored violations in line with sensor data, and their review by a person.

Data from the device buffer arrives late and out of order. Episodes are therefore computed
from all events of the shipment every time and then reconciled with the stored violations.
"""

from datetime import timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from ..errors import conflict, not_found
from ..models import (
    Claim,
    ClaimStatus,
    EventKind,
    Handoff,
    Seal,
    SensorEvent,
    Shipment,
    TemperatureReading,
    User,
    Violation,
    ViolationKind,
    ViolationStatus,
    claim_violations,
    utcnow,
)
from . import settings
from .audit import audit
from .detection import (
    Episode,
    carrier_at,
    opening_episodes,
    shock_episodes,
    temperature_episodes,
)
from .shipments import lock_shipment

# Seal violations are created during a handoff and do not depend on sensor data.
SENSOR_KINDS = (ViolationKind.shock, ViolationKind.temperature, ViolationKind.opening)
LID_EVENTS = (EventKind.open, EventKind.close)
DECIDED = (ClaimStatus.approved, ClaimStatus.rejected)
FUTURE_MARGIN = timedelta(minutes=10)


def rebuild(db: Session, shipment_id: int) -> None:
    """Recompute violations of the shipment from its current sensor data."""
    shipment = lock_shipment(db, shipment_id)
    if shipment.archived_at:
        return
    unmatched = _stored_sensor_violations(db, shipment_id)
    handoffs = db.scalars(select(Handoff).where(Handoff.shipment_id == shipment_id)).all()

    for episode in _detect_episodes(db, shipment):
        violation = _find_match(unmatched, episode)
        if violation is None:
            violation = Violation(shipment_id=shipment_id, status=ViolationStatus.detected)
            db.add(violation)
        else:
            unmatched.remove(violation)
            if not _may_update(db, violation, episode):
                continue
        _copy_episode(violation, episode)
        violation.responsible_carrier_id = carrier_at(handoffs, episode.started_at)

    _delete_outdated(db, unmatched)
    db.flush()


def review(
    db: Session, user: User, violation_id: int, confirm: bool, note: str | None
) -> Violation:
    violation = db.get(Violation, violation_id)
    if not violation:
        raise not_found("Порушення")
    lock_shipment(db, violation.shipment_id)
    db.refresh(violation)
    if _in_decided_claim(db, violation_id):
        raise conflict("claim_decided", "За цим порушенням уже ухвалено рішення щодо претензії")

    violation.status = ViolationStatus.confirmed if confirm else ViolationStatus.dismissed
    violation.reviewed_by_id = user.id
    violation.reviewed_at = utcnow()
    violation.review_note = note
    action = "violation.confirm" if confirm else "violation.dismiss"
    audit(db, user, action, "violation", violation_id, note=note)
    db.flush()
    return violation


def _detect_episodes(db: Session, shipment: Shipment) -> list[Episode]:
    config = settings.get_all(db)
    # After delivery the recipient holds the parcel, so later events are ignored.
    until = shipment.delivered_at or utcnow() + FUTURE_MARGIN
    events = db.execute(
        select(SensorEvent.occurred_at, SensorEvent.kind, SensorEvent.peak_g).where(
            SensorEvent.shipment_id == shipment.id, SensorEvent.occurred_at <= until
        )
    ).all()
    readings = db.execute(
        select(TemperatureReading.measured_at, TemperatureReading.celsius).where(
            TemperatureReading.shipment_id == shipment.id,
            TemperatureReading.measured_at <= until,
        )
    ).all()
    sealed_periods = db.execute(
        select(Seal.applied_at, Seal.removed_at).where(Seal.shipment_id == shipment.id)
    ).all()

    shocks = [(e.occurred_at, e.peak_g) for e in events if e.kind is EventKind.shock]
    lid_events = [(e.occurred_at, e.kind) for e in events if e.kind in LID_EVENTS]
    temperatures = [(r.measured_at, r.celsius) for r in readings]
    return [
        *shock_episodes(shocks, shipment.shock_limit_g, config),
        *temperature_episodes(temperatures, shipment.temp_min_c, shipment.temp_max_c, config),
        *opening_episodes(lid_events, [tuple(period) for period in sealed_periods]),
    ]


def _stored_sensor_violations(db: Session, shipment_id: int) -> list[Violation]:
    query = (
        select(Violation)
        .where(Violation.shipment_id == shipment_id, Violation.kind.in_(SENSOR_KINDS))
        .order_by(Violation.started_at)
    )
    return list(db.scalars(query))


def _find_match(violations: list[Violation], episode: Episode) -> Violation | None:
    """Find a stored violation of the same kind that overlaps the episode in time."""
    overlapping = [
        violation
        for violation in violations
        if violation.kind is episode.kind
        and violation.started_at <= episode.ended_at
        and violation.ended_at >= episode.started_at
    ]
    # A reviewed violation comes first, so that a human decision is not duplicated.
    overlapping.sort(key=lambda violation: violation.status is ViolationStatus.detected)
    return overlapping[0] if overlapping else None


def _may_update(db: Session, violation: Violation, episode: Episode) -> bool:
    """Keep a reviewed violation as is, unless new data shows a more severe event."""
    if violation.status is ViolationStatus.detected:
        return True
    is_worse = episode.severity.rank > violation.severity.rank
    if not is_worse or _in_decided_claim(db, violation.id):
        return False
    audit(
        db,
        None,
        "violation.reopen",
        "violation",
        violation.id,
        old=violation.severity.value,
        new=episode.severity.value,
    )
    violation.status = ViolationStatus.detected
    return True


def _copy_episode(violation: Violation, episode: Episode) -> None:
    violation.kind = episode.kind
    violation.severity = episode.severity
    violation.started_at = episode.started_at
    violation.ended_at = episode.ended_at
    violation.peak_value = episode.peak
    violation.limit_value = episode.limit
    violation.event_count = episode.count


def _delete_outdated(db: Session, violations: list[Violation]) -> None:
    """Delete unreviewed violations that current data no longer supports."""
    for violation in violations:
        if violation.status is ViolationStatus.detected:
            db.execute(
                delete(claim_violations).where(claim_violations.c.violation_id == violation.id)
            )
            db.delete(violation)


def _in_decided_claim(db: Session, violation_id: int) -> bool:
    decided_claim = exists().where(
        claim_violations.c.violation_id == violation_id,
        claim_violations.c.claim_id == Claim.id,
        Claim.status.in_(DECIDED),
    )
    return bool(db.scalar(select(decided_claim)))
