"""Shipments, their seals, handoffs, journal and sensor data."""

from fastapi import APIRouter, Query
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import Role, Shipment, ShipmentStatus, TemperatureReading
from ..schemas import (
    DeliverIn,
    EventOut,
    HandoffAccept,
    HandoffIn,
    HandoffOut,
    JournalOut,
    JournalPage,
    Page,
    ReadingOut,
    SealIn,
    SealOut,
    SealRemoveIn,
    ShipmentCreated,
    ShipmentIn,
    ShipmentOut,
    ShipmentPatch,
)
from ..services import archive, handoffs, journal, passport, seals, shipments, telemetry
from ..services.seals import SealInspection
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/shipments", tags=["Відправлення"])
CAN_MOVE = [require(Role.dispatcher, Role.operator)]


@router.get("", response_model=Page[ShipmentOut], summary="Перелік доступних відправлень")
def list_shipments(
    user: CurrentUser,
    db: Db,
    status: ShipmentStatus | None = None,
    tracking_code: str | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
):
    query = select(Shipment)
    condition = shipments.visible_filter(user)
    if condition is not None:
        query = query.where(condition)
    if status:
        query = query.where(Shipment.status == status)
    if tracking_code:
        query = query.where(Shipment.tracking_code == tracking_code.upper())
    return paginate(db, query, Shipment.id.desc(), limit, offset)


@router.post(
    "",
    response_model=ShipmentCreated,
    status_code=201,
    summary="Створити відправлення",
    dependencies=[require(Role.customer, Role.dispatcher)],
)
def create_shipment(data: ShipmentIn, user: CurrentUser, db: Db):
    shipment, pin = shipments.create(db, user, data.model_dump())
    db.commit()
    return ShipmentCreated(**ShipmentOut.model_validate(shipment).model_dump(), delivery_pin=pin)


@router.get("/{shipment_id}", response_model=ShipmentOut, summary="Картка відправлення")
def get_shipment(shipment_id: int, user: CurrentUser, db: Db):
    return shipments.ensure_visible(db, user, shipment_id)


@router.patch(
    "/{shipment_id}",
    response_model=ShipmentOut,
    summary="Змінити параметри до опломбування",
    dependencies=[require(Role.customer, Role.dispatcher)],
)
def update_shipment(shipment_id: int, data: ShipmentPatch, user: CurrentUser, db: Db):
    shipment = shipments.update(db, user, shipment_id, data.model_dump(exclude_unset=True))
    db.commit()
    return shipment


@router.delete(
    "/{shipment_id}",
    response_model=ShipmentOut,
    summary="Скасувати до першої передачі",
    dependencies=[require(Role.customer, Role.dispatcher)],
)
def cancel_shipment(
    shipment_id: int, user: CurrentUser, db: Db, reason: str = Query(min_length=3, max_length=500)
):
    shipment = shipments.cancel(db, user, shipment_id, reason)
    db.commit()
    return shipment


@router.get("/{shipment_id}/passport", summary="Цифровий паспорт (поточний або з архіву)")
def get_passport(shipment_id: int, user: CurrentUser, db: Db) -> dict:
    return archive.get_passport(db, shipments.ensure_visible(db, user, shipment_id))


@router.get("/{shipment_id}/route", summary="Маршрут передач у GeoJSON для карти")
def get_route(shipment_id: int, user: CurrentUser, db: Db) -> dict:
    return passport.route_geojson(db, shipments.ensure_visible(db, user, shipment_id))


@router.get(
    "/{shipment_id}/journal",
    response_model=JournalPage,
    summary="Журнал із перевіркою ланцюга хешів",
)
def get_journal(shipment_id: int, user: CurrentUser, db: Db):
    shipments.ensure_visible(db, user, shipment_id)
    items = journal.entries(db, shipment_id)
    broken = journal.first_broken_seq(items)
    return JournalPage(
        items=[JournalOut.model_validate(i) for i in items],
        valid=broken is None,
        first_broken_seq=broken,
    )


@router.get("/{shipment_id}/seals", response_model=list[SealOut], summary="Пломби")
def list_seals(shipment_id: int, user: CurrentUser, db: Db):
    return shipments.ensure_visible(db, user, shipment_id).seals


@router.post(
    "/{shipment_id}/seals",
    response_model=SealOut,
    status_code=201,
    dependencies=CAN_MOVE,
    summary="Накласти пломбу",
)
def apply_seal(shipment_id: int, data: SealIn, user: CurrentUser, db: Db):
    seal = seals.apply(db, user, shipment_id, data.code)
    db.commit()
    return seal


@router.post(
    "/{shipment_id}/seals/remove",
    response_model=SealOut,
    dependencies=CAN_MOVE,
    summary="Офіційно зняти пломбу",
)
def remove_seal(shipment_id: int, data: SealRemoveIn, user: CurrentUser, db: Db):
    seal = seals.remove(db, user, shipment_id, data.basis)
    db.commit()
    return seal


@router.get("/{shipment_id}/handoffs", response_model=list[HandoffOut], summary="Передачі посилки")
def list_handoffs(shipment_id: int, user: CurrentUser, db: Db):
    return shipments.ensure_visible(db, user, shipment_id).handoffs


@router.post(
    "/{shipment_id}/handoffs",
    response_model=HandoffOut,
    status_code=201,
    summary="Розпочати передачу",
    dependencies=[require(Role.customer, Role.dispatcher, Role.operator)],
)
def initiate_handoff(shipment_id: int, data: HandoffIn, user: CurrentUser, db: Db):
    handoff = handoffs.initiate(db, user, shipment_id, data.to_carrier_id, data.point_id)
    db.commit()
    return handoff


@router.post(
    "/{shipment_id}/deliver",
    response_model=HandoffOut,
    dependencies=CAN_MOVE,
    summary="Вручити за PIN",
)
def deliver(shipment_id: int, data: DeliverIn, user: CurrentUser, db: Db):
    handoff = handoffs.deliver(db, user, shipment_id, data.pin, _inspection(data))
    db.commit()
    return handoff


@router.post(
    "/{shipment_id}/pin/unlock",
    status_code=204,
    dependencies=[require(Role.dispatcher)],
    summary="Скинути лічильник спроб PIN",
)
def unlock_pin(shipment_id: int, user: CurrentUser, db: Db) -> None:
    shipments.unlock_pin(db, user, shipment_id)
    db.commit()


@router.get("/{shipment_id}/events", response_model=list[EventOut], summary="Події датчика")
def list_events(shipment_id: int, user: CurrentUser, db: Db, after_id: int = 0, limit: Limit = 200):
    shipments.ensure_visible(db, user, shipment_id)
    return telemetry.shipment_events(db, shipment_id, after_id, limit)


@router.get(
    "/{shipment_id}/temperature", response_model=Page[ReadingOut], summary="Виміри температури"
)
def list_readings(
    shipment_id: int, user: CurrentUser, db: Db, limit: Limit = 200, offset: Offset = 0
):
    shipments.ensure_visible(db, user, shipment_id)
    return paginate(
        db,
        select(TemperatureReading).where(TemperatureReading.shipment_id == shipment_id),
        TemperatureReading.measured_at,
        limit,
        offset,
    )


def _inspection(data: HandoffAccept) -> SealInspection:
    return SealInspection(code=data.seal_code_observed, intact=data.seal_intact, note=data.note)
