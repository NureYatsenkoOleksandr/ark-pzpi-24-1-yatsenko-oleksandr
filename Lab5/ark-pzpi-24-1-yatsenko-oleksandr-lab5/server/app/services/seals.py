"""Applying, removing and checking seals."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import conflict
from ..models import (
    Handoff,
    HandoffStatus,
    Seal,
    SealStatus,
    Severity,
    Shipment,
    ShipmentStatus,
    User,
    Violation,
    ViolationKind,
    utcnow,
)
from . import journal
from .audit import audit
from .shipments import ensure_holder, lock_shipment

FINISHED = (ShipmentStatus.delivered, ShipmentStatus.cancelled)


@dataclass(frozen=True)
class SealInspection:
    """What an operator saw while examining the seal."""

    code: str
    intact: bool
    note: str | None = None


def find_active(db: Session, shipment_id: int) -> Seal | None:
    return db.scalar(
        select(Seal).where(Seal.shipment_id == shipment_id, Seal.status == SealStatus.active)
    )


def ensure_no_pending_handoff(db: Session, shipment_id: int, message: str) -> None:
    pending = db.scalar(
        select(Handoff.id).where(
            Handoff.shipment_id == shipment_id, Handoff.status == HandoffStatus.pending
        )
    )
    if pending:
        raise conflict("handoff_pending", message)


def apply(db: Session, user: User, shipment_id: int, code: str) -> Seal:
    shipment = lock_shipment(db, shipment_id)
    if shipment.status in FINISHED:
        raise conflict("finished", "Відправлення вже завершено")
    if shipment.current_carrier_id is not None:
        ensure_holder(user, shipment)
    if find_active(db, shipment_id):
        raise conflict("seal_exists", "На посилці вже є чинна пломба")
    if db.scalar(select(Seal.id).where(Seal.code == code)):
        raise conflict("seal_used", "Пломбу з таким номером уже використано")

    seal = Seal(shipment_id=shipment_id, code=code, applied_by_id=user.id, applied_at=utcnow())
    db.add(seal)
    if shipment.status is ShipmentStatus.created:
        shipment.status = ShipmentStatus.sealed
    db.flush()
    journal.append(db, shipment, user, "seal_applied", code=code)
    return seal


def remove(db: Session, user: User, shipment_id: int, basis: str) -> Seal:
    """Remove a seal officially, e.g. for an inspection.

    Opening the box is allowed from this moment until a new seal is applied.
    """
    shipment = lock_shipment(db, shipment_id)
    ensure_holder(user, shipment)
    ensure_no_pending_handoff(db, shipment_id, "Спершу завершіть розпочату передачу")
    seal = find_active(db, shipment_id)
    if not seal:
        raise conflict("no_seal", "Чинної пломби немає")

    seal.status = SealStatus.removed
    seal.removed_at = utcnow()
    seal.removed_by_id = user.id
    seal.removal_basis = basis
    journal.append(db, shipment, user, "seal_removed", code=seal.code, basis=basis)
    audit(db, user, "seal.remove", "shipment", shipment_id, code=seal.code, basis=basis)
    return seal


def verify_on_handoff(
    db: Session, shipment: Shipment, handoff: Handoff, inspection: SealInspection
) -> bool:
    """Compare the inspected seal with the active one.

    A mismatch is recorded as a violation by the side that handed the parcel over.
    """
    seal = find_active(db, shipment.id)
    if seal and inspection.intact and inspection.code == seal.code:
        return True

    if seal:
        seal.status = SealStatus.broken
        seal.removed_at = handoff.resolved_at
        seal.removed_by_id = handoff.resolved_by_id
        seal.removal_basis = f"Розбіжність під час передачі №{handoff.id}"
    db.add(
        Violation(
            shipment_id=shipment.id,
            kind=ViolationKind.seal,
            severity=Severity.critical,
            started_at=handoff.resolved_at,
            ended_at=handoff.resolved_at,
            responsible_carrier_id=handoff.from_carrier_id,
        )
    )
    return False
