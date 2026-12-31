"""Reference data: carriers and handoff points."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import conflict, not_found
from ..models import Carrier, HandoffPoint, User
from .audit import audit

ReferenceModel = type[Carrier] | type[HandoffPoint]
_AUDIT_NAMES = {Carrier: "carrier", HandoffPoint: "point"}


def create(db: Session, user: User, model: ReferenceModel, values: dict) -> Carrier | HandoffPoint:
    if db.scalar(select(model.id).where(model.code == values["code"])):
        raise conflict("code_taken", "Код уже використано")
    record = model(**values)
    db.add(record)
    db.flush()
    entity = _AUDIT_NAMES[model]
    audit(db, user, f"{entity}.create", entity, record.id)
    return record


def update(
    db: Session, user: User, model: ReferenceModel, record_id: int, changes: dict
) -> Carrier | HandoffPoint:
    record = db.get(model, record_id)
    if not record:
        raise not_found("Довідник")
    for field, value in changes.items():
        setattr(record, field, value)
    entity = _AUDIT_NAMES[model]
    audit(db, user, f"{entity}.update", entity, record_id, **changes)
    return record


def disable(db: Session, user: User, model: ReferenceModel, record_id: int) -> None:
    """Reference records are never deleted because the parcel history refers to them."""
    update(db, user, model, record_id, {"is_active": False})
