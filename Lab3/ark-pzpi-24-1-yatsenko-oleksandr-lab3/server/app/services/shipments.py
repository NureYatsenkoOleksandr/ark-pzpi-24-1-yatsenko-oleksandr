import secrets

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..errors import conflict, forbidden, invalid, not_found
from ..models import (
    Handoff,
    HandoffPoint,
    HandoffStatus,
    Role,
    Shipment,
    ShipmentStatus,
    User,
)
from ..security import hash_secret
from . import journal
from .audit import audit

STAFF = (Role.admin, Role.dispatcher, Role.claims_agent)
PIN_DIGITS = 6
CODE_PREFIX = "PP"
CODE_LENGTH = 10
# Without 0/O and 1/I, which are easy to confuse on a label.
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def lock_shipment(db: Session, shipment_id: int) -> Shipment:
    """Lock the row, so that checking the state and changing it are one operation."""
    shipment = db.scalar(
        select(Shipment)
        .where(Shipment.id == shipment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not shipment:
        raise not_found("Відправлення")
    return shipment


def visible_filter(user: User):
    """Return an SQL condition for visible shipments, or None if the user sees all of them."""
    if user.role in STAFF:
        return None
    if user.role is Role.customer:
        return or_(Shipment.sender_id == user.id, Shipment.recipient_id == user.id)
    handled_by_carrier = select(Handoff.shipment_id).where(
        or_(Handoff.from_carrier_id == user.carrier_id, Handoff.to_carrier_id == user.carrier_id)
    )
    return or_(Shipment.current_carrier_id == user.carrier_id, Shipment.id.in_(handled_by_carrier))


def ensure_visible(db: Session, user: User, shipment_id: int) -> Shipment:
    query = select(Shipment).where(Shipment.id == shipment_id)
    condition = visible_filter(user)
    if condition is not None:
        query = query.where(condition)
    shipment = db.scalar(query)
    # The reply is the same for a missing shipment and for somebody else's one.
    if not shipment:
        raise not_found("Відправлення")
    return shipment


def ensure_holder(user: User, shipment: Shipment) -> None:
    """Allow only a dispatcher or an operator of the carrier that holds the parcel now."""
    if user.role in (Role.admin, Role.dispatcher):
        return
    if user.role is not Role.operator or shipment.current_carrier_id != user.carrier_id:
        raise forbidden("Посилка перебуває не у вашого перевізника")


def active_point(db: Session, point_id: int) -> HandoffPoint:
    point = db.get(HandoffPoint, point_id)
    if not point or not point.is_active:
        raise invalid("bad_point", "Точка передачі не існує або вимкнена")
    return point


def create(db: Session, user: User, data: dict) -> tuple[Shipment, str]:
    """Create a shipment and return it with the delivery PIN.

    The PIN is returned only once: the database keeps its hash.
    """
    if data["origin_point_id"] == data["destination_point_id"]:
        raise invalid("same_point", "Точки відправлення та призначення збігаються")
    sender = _resolve_sender(db, user, data["sender_id"])
    for key in ("origin_point_id", "destination_point_id"):
        active_point(db, data[key])

    own_fields = {k: v for k, v in data.items() if k not in ("sender_id", "recipient_email")}
    pin = f"{secrets.randbelow(10**PIN_DIGITS):0{PIN_DIGITS}d}"
    shipment = Shipment(
        **own_fields,
        sender_id=sender.id,
        recipient_id=_find_recipient_id(db, data["recipient_email"]),
        tracking_code=_new_tracking_code(),
        delivery_pin_hash=hash_secret(pin),
    )
    db.add(shipment)
    db.flush()
    journal.append(db, shipment, user, "created", tracking_code=shipment.tracking_code)
    audit(db, user, "shipment.create", "shipment", shipment.id)
    return shipment, pin


def update(db: Session, user: User, shipment_id: int, data: dict) -> Shipment:
    shipment = _lock_for_sender(db, user, shipment_id)
    if shipment.status is not ShipmentStatus.created:
        raise conflict("already_sealed", "Параметри можна змінити лише до накладання пломби")
    for key, value in data.items():
        setattr(shipment, key, value)
    if shipment.temp_min_c >= shipment.temp_max_c:
        raise invalid("temp_range", "Нижня межа температури має бути меншою за верхню")
    journal.append(db, shipment, user, "updated", fields=sorted(data))
    audit(db, user, "shipment.update", "shipment", shipment.id, fields=sorted(data))
    return shipment


def unlock_pin(db: Session, user: User, shipment_id: int) -> None:
    lock_shipment(db, shipment_id).pin_attempts = 0
    audit(db, user, "shipment.unlock_pin", "shipment", shipment_id)


def cancel(db: Session, user: User, shipment_id: int, reason: str) -> Shipment:
    shipment = _lock_for_sender(db, user, shipment_id)
    if shipment.status not in (ShipmentStatus.created, ShipmentStatus.sealed):
        raise conflict("already_moving", "Скасувати можна лише до першої передачі")
    for handoff in shipment.handoffs:
        if handoff.status is HandoffStatus.pending:
            handoff.status = HandoffStatus.cancelled
    shipment.status = ShipmentStatus.cancelled
    journal.append(db, shipment, user, "cancelled", reason=reason)
    audit(db, user, "shipment.cancel", "shipment", shipment.id, reason=reason)
    return shipment


def _lock_for_sender(db: Session, user: User, shipment_id: int) -> Shipment:
    """Lock a shipment that the user may change: a customer changes only own shipments."""
    ensure_visible(db, user, shipment_id)
    shipment = lock_shipment(db, shipment_id)
    if user.role is Role.customer and shipment.sender_id != user.id:
        raise forbidden()
    return shipment


def _resolve_sender(db: Session, user: User, sender_id: int | None) -> User:
    if user.role is Role.customer:
        if sender_id not in (None, user.id):
            raise forbidden("Клієнт створює відправлення лише від свого імені")
        return user
    sender = db.get(User, sender_id) if sender_id else None
    if not sender or sender.role is not Role.customer:
        raise invalid("bad_sender", "Вкажіть sender_id чинного клієнта")
    return sender


def _find_recipient_id(db: Session, email: str | None) -> int | None:
    if not email:
        return None
    return db.scalar(select(User.id).where(User.email == email.lower()))


def _new_tracking_code() -> str:
    return CODE_PREFIX + "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
