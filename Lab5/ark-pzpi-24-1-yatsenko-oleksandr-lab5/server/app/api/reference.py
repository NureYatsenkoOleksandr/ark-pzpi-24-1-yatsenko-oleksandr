"""Reference data: carriers and handoff points."""

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import Carrier, HandoffPoint, PointKind, Role
from ..schemas import CarrierIn, CarrierOut, CarrierPatch, Page, PointIn, PointOut, PointPatch
from ..services import reference
from .common import Limit, Offset, paginate

router = APIRouter(tags=["Довідники"])
CAN_EDIT = [require(Role.dispatcher)]


@router.get("/carriers", response_model=Page[CarrierOut], summary="Перевізники")
def list_carriers(_: CurrentUser, db: Db, limit: Limit = 50, offset: Offset = 0):
    return paginate(db, select(Carrier), Carrier.id, limit, offset)


@router.post(
    "/carriers",
    response_model=CarrierOut,
    status_code=201,
    dependencies=CAN_EDIT,
    summary="Додати перевізника",
)
def create_carrier(data: CarrierIn, user: CurrentUser, db: Db):
    carrier = reference.create(db, user, Carrier, data.model_dump())
    db.commit()
    return carrier


@router.patch(
    "/carriers/{carrier_id}",
    response_model=CarrierOut,
    dependencies=CAN_EDIT,
    summary="Змінити перевізника",
)
def update_carrier(carrier_id: int, data: CarrierPatch, user: CurrentUser, db: Db):
    changes = data.model_dump(exclude_unset=True)
    carrier = reference.update(db, user, Carrier, carrier_id, changes)
    db.commit()
    return carrier


@router.delete(
    "/carriers/{carrier_id}", status_code=204, dependencies=CAN_EDIT, summary="Вимкнути перевізника"
)
def disable_carrier(carrier_id: int, user: CurrentUser, db: Db) -> None:
    reference.disable(db, user, Carrier, carrier_id)
    db.commit()


@router.get("/points", response_model=Page[PointOut], summary="Точки передачі")
def list_points(
    _: CurrentUser,
    db: Db,
    kind: PointKind | None = None,
    active: bool | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(HandoffPoint)
    if kind:
        query = query.where(HandoffPoint.kind == kind)
    if active is not None:
        query = query.where(HandoffPoint.is_active == active)
    return paginate(db, query, HandoffPoint.id, limit, offset)


@router.post(
    "/points",
    response_model=PointOut,
    status_code=201,
    dependencies=CAN_EDIT,
    summary="Додати точку",
)
def create_point(data: PointIn, user: CurrentUser, db: Db):
    point = reference.create(db, user, HandoffPoint, data.model_dump())
    db.commit()
    return point


@router.patch(
    "/points/{point_id}", response_model=PointOut, dependencies=CAN_EDIT, summary="Змінити точку"
)
def update_point(point_id: int, data: PointPatch, user: CurrentUser, db: Db):
    changes = data.model_dump(exclude_unset=True, mode="json")
    point = reference.update(db, user, HandoffPoint, point_id, changes)
    db.commit()
    return point


@router.delete(
    "/points/{point_id}", status_code=204, dependencies=CAN_EDIT, summary="Вимкнути точку"
)
def disable_point(point_id: int, user: CurrentUser, db: Db) -> None:
    reference.disable(db, user, HandoffPoint, point_id)
    db.commit()
