"""Detected violations and their review."""

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import (
    Role,
    Shipment,
    Violation,
    ViolationKind,
    ViolationStatus,
)
from ..schemas import (
    Page,
    ReviewIn,
    ViolationOut,
)
from ..services import shipments, violations
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/violations", tags=["Порушення"])


@router.get("", response_model=Page[ViolationOut], summary="Порушення з фільтрами")
def list_violations(
    user: CurrentUser,
    db: Db,
    shipment_id: int | None = None,
    status: ViolationStatus | None = None,
    kind: ViolationKind | None = None,
    carrier_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(Violation)
    condition = shipments.visible_filter(user)
    if condition is not None:
        query = query.join(Shipment, Shipment.id == Violation.shipment_id).where(condition)
    filters = {
        Violation.shipment_id: shipment_id,
        Violation.status: status,
        Violation.kind: kind,
        Violation.responsible_carrier_id: carrier_id,
    }
    for column, value in filters.items():
        if value is not None:
            query = query.where(column == value)
    return paginate(db, query, Violation.started_at.desc(), limit, offset)


@router.post(
    "/{violation_id}/review",
    response_model=ViolationOut,
    summary="Підтвердити або відхилити",
    dependencies=[require(Role.dispatcher, Role.claims_agent)],
)
def review_violation(violation_id: int, data: ReviewIn, user: CurrentUser, db: Db):
    violation = violations.review(db, user, violation_id, data.confirm, data.note)
    db.commit()
    return violation
