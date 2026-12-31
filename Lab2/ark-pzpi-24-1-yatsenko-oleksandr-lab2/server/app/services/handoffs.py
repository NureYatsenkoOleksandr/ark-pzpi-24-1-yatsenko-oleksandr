"""Two-step handoff of a parcel between operators and delivery to the recipient."""

from sqlalchemy.orm import Session

from ..errors import DomainError, conflict, forbidden, invalid, not_found
from ..models import (
    Carrier,
    Handoff,
    HandoffKind,
    HandoffStatus,
    Role,
    Shipment,
    ShipmentStatus,
    User,
    utcnow,
)
from ..security import verify_secret
from . import devices, journal, seals
from .audit import audit
from .seals import SealInspection
from .shipments import active_point, ensure_holder, ensure_visible, lock_shipment

MAX_PIN_ATTEMPTS = 5
READY_FOR_HANDOFF = (ShipmentStatus.sealed, ShipmentStatus.in_transit)


def initiate(
    db: Session, user: User, shipment_id: int, to_carrier_id: int, point_id: int
) -> Handoff:
    ensure_visible(db, user, shipment_id)
    shipment = lock_shipment(db, shipment_id)
    _ensure_can_initiate(user, shipment)
    _ensure_ready_for_handoff(db, shipment)
    _ensure_valid_receiver(db, shipment, to_carrier_id)
    active_point(db, point_id)

    is_first = shipment.current_carrier_id is None
    handoff = Handoff(
        shipment_id=shipment_id,
        kind=HandoffKind.pickup if is_first else HandoffKind.transfer,
        from_carrier_id=shipment.current_carrier_id,
        to_carrier_id=to_carrier_id,
        point_id=point_id,
        initiated_by_id=user.id,
        initiated_at=utcnow(),
    )
    db.add(handoff)
    db.flush()
    journal.append(
        db,
        shipment,
        user,
        "handoff_initiated",
        handoff_id=handoff.id,
        from_carrier_id=handoff.from_carrier_id,
        to_carrier_id=to_carrier_id,
        point_id=point_id,
    )
    return handoff


def accept(db: Session, user: User, handoff_id: int, inspection: SealInspection) -> Handoff:
    shipment, handoff = _lock_pending(db, handoff_id)
    _ensure_receiver(user, handoff)
    _resolve(handoff, user, HandoffStatus.accepted)
    seal_ok = _record_inspection(db, shipment, handoff, inspection)

    shipment.current_carrier_id = handoff.to_carrier_id
    shipment.status = ShipmentStatus.in_transit
    _log_receipt(db, shipment, user, "handoff_accepted", handoff, seal_ok)
    return handoff


def reject(db: Session, user: User, handoff_id: int, reason: str) -> Handoff:
    shipment, handoff = _lock_pending(db, handoff_id)
    _ensure_receiver(user, handoff)
    _resolve(handoff, user, HandoffStatus.rejected)
    handoff.note = reason
    journal.append(db, shipment, user, "handoff_rejected", handoff_id=handoff.id, reason=reason)
    return handoff


def cancel(db: Session, user: User, handoff_id: int) -> Handoff:
    shipment, handoff = _lock_pending(db, handoff_id)
    is_dispatcher = user.role in (Role.admin, Role.dispatcher)
    if not is_dispatcher and user.id != handoff.initiated_by_id:
        raise forbidden("Скасувати передачу може її ініціатор або диспетчер")
    _resolve(handoff, user, HandoffStatus.cancelled)
    journal.append(db, shipment, user, "handoff_cancelled", handoff_id=handoff.id)
    return handoff


def deliver(
    db: Session, user: User, shipment_id: int, pin: str, inspection: SealInspection
) -> Handoff:
    """Deliver the parcel: the recipient tells the PIN, the operator records the seal state."""
    shipment = lock_shipment(db, shipment_id)
    ensure_holder(user, shipment)
    if shipment.status is not ShipmentStatus.in_transit:
        raise conflict("bad_status", "Вручити можна лише посилку в дорозі")
    seals.ensure_no_pending_handoff(db, shipment_id, "Спершу завершіть розпочату передачу")
    _check_pin(db, user, shipment, pin)

    now = utcnow()
    handoff = Handoff(
        shipment_id=shipment_id,
        kind=HandoffKind.delivery,
        status=HandoffStatus.accepted,
        from_carrier_id=shipment.current_carrier_id,
        to_carrier_id=None,
        point_id=shipment.destination_point_id,
        initiated_by_id=user.id,
        initiated_at=now,
        resolved_by_id=user.id,
        resolved_at=now,
    )
    db.add(handoff)
    db.flush()
    seal_ok = _record_inspection(db, shipment, handoff, inspection)

    shipment.status = ShipmentStatus.delivered
    shipment.delivered_at = now
    shipment.current_carrier_id = None
    devices.release_from_shipment(db, shipment_id, now)
    _log_receipt(db, shipment, user, "delivered", handoff, seal_ok)
    return handoff


def _ensure_can_initiate(user: User, shipment: Shipment) -> None:
    if shipment.current_carrier_id is not None:
        ensure_holder(user, shipment)
    elif user.role is Role.customer and user.id != shipment.sender_id:
        raise forbidden("Першу передачу розпочинає відправник")


def _ensure_ready_for_handoff(db: Session, shipment: Shipment) -> None:
    if shipment.status not in READY_FOR_HANDOFF:
        raise conflict("bad_status", f"Передача неможлива у стані {shipment.status.value}")
    if not seals.find_active(db, shipment.id):
        raise conflict("no_seal", "Передавати можна лише опломбовану посилку")
    seals.ensure_no_pending_handoff(db, shipment.id, "Попередню передачу ще не підтверджено")


def _ensure_valid_receiver(db: Session, shipment: Shipment, to_carrier_id: int) -> None:
    carrier = db.get(Carrier, to_carrier_id)
    if not carrier or not carrier.is_active:
        raise invalid("bad_carrier", "Перевізник не існує або вимкнений")
    if to_carrier_id == shipment.current_carrier_id:
        raise invalid("same_carrier", "Посилка вже в цього перевізника")


def _lock_pending(db: Session, handoff_id: int) -> tuple[Shipment, Handoff]:
    handoff = db.get(Handoff, handoff_id)
    if not handoff:
        raise not_found("Передача")
    shipment = lock_shipment(db, handoff.shipment_id)
    # Another request may have resolved the handoff while this one waited for the lock.
    db.refresh(handoff)
    if handoff.status is not HandoffStatus.pending:
        raise conflict("not_pending", "Передачу вже завершено")
    return shipment, handoff


def _ensure_receiver(user: User, handoff: Handoff) -> None:
    if user.role is Role.admin:
        return
    if user.role is not Role.operator or user.carrier_id != handoff.to_carrier_id:
        raise forbidden("Рішення ухвалює оператор перевізника, який приймає посилку")


def _resolve(handoff: Handoff, user: User, status: HandoffStatus) -> None:
    handoff.status = status
    handoff.resolved_at = utcnow()
    handoff.resolved_by_id = user.id


def _record_inspection(
    db: Session, shipment: Shipment, handoff: Handoff, inspection: SealInspection
) -> bool:
    handoff.seal_code_observed = inspection.code
    handoff.seal_intact = inspection.intact
    handoff.note = inspection.note
    return seals.verify_on_handoff(db, shipment, handoff, inspection)


def _log_receipt(  # noqa: PLR0913 - the journal entry needs all of these facts
    db: Session, shipment: Shipment, user: User, action: str, handoff: Handoff, seal_ok: bool
) -> None:
    journal.append(
        db,
        shipment,
        user,
        action,
        handoff_id=handoff.id,
        seal_code_observed=handoff.seal_code_observed,
        seal_intact=handoff.seal_intact,
        seal_ok=seal_ok,
        note=handoff.note,
    )


def _check_pin(db: Session, user: User, shipment: Shipment, pin: str) -> None:
    if shipment.pin_attempts >= MAX_PIN_ATTEMPTS:
        raise DomainError(423, "pin_locked", "Вичерпано спроби PIN; лічильник скидає диспетчер")
    if verify_secret(pin, shipment.delivery_pin_hash):
        return
    shipment.pin_attempts += 1
    audit(db, user, "shipment.bad_pin", "shipment", shipment.id, attempt=shipment.pin_attempts)
    # The counter must survive the error response, which would otherwise roll it back.
    db.commit()
    raise invalid("bad_pin", "PIN не збігається")
