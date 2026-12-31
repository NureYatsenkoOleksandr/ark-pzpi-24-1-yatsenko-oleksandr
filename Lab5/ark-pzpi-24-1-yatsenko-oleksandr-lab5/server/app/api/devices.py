"""Management of sensors."""

from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, require
from ..models import Device, Role
from ..schemas import (
    BindIn,
    BindingOut,
    DeviceCreated,
    DeviceIn,
    DeviceOut,
    DevicePatch,
    Page,
)
from ..services import devices
from .common import Limit, Offset, paginate

router = APIRouter(prefix="/devices", tags=["Пристрої"], dependencies=[require(Role.dispatcher)])


@router.get("", response_model=Page[DeviceOut], summary="Перелік пристроїв")
def list_devices(db: Db, limit: Limit = 50, offset: Offset = 0):
    return paginate(db, select(Device), Device.id, limit, offset)


@router.post("", response_model=DeviceCreated, status_code=201, summary="Зареєструвати пристрій")
def create_device(data: DeviceIn, user: CurrentUser, db: Db):
    device, key = devices.register(db, user, data.serial)
    db.commit()
    return _with_key(device, key)


@router.patch("/{device_id}", response_model=DeviceOut, summary="Віддалено змінити налаштування")
def update_device(device_id: int, data: DevicePatch, user: CurrentUser, db: Db):
    device = devices.update(db, user, device_id, data.model_dump(exclude_unset=True))
    db.commit()
    return device


@router.post("/{device_id}/key", response_model=DeviceCreated, summary="Перевипустити ключ")
def rotate_key(device_id: int, user: CurrentUser, db: Db):
    device, key = devices.rotate_key(db, user, device_id)
    db.commit()
    return _with_key(device, key)


@router.get("/{device_id}/bindings", response_model=list[BindingOut], summary="Історія прив'язок")
def list_bindings(device_id: int, db: Db):
    return devices.list_bindings(db, device_id)


@router.post(
    "/{device_id}/bind", response_model=BindingOut, status_code=201, summary="Прив'язати до посилки"
)
def bind(device_id: int, data: BindIn, user: CurrentUser, db: Db):
    binding = devices.bind(db, user, device_id, data.shipment_id)
    db.commit()
    return binding


@router.post("/{device_id}/unbind", response_model=BindingOut, summary="Відв'язати від посилки")
def unbind(device_id: int, user: CurrentUser, db: Db):
    binding = devices.unbind(db, user, device_id)
    db.commit()
    return binding


def _with_key(device: Device, key: str) -> DeviceCreated:
    return DeviceCreated(**DeviceOut.model_validate(device).model_dump(), key=key)
