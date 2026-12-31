"""Endpoints used by the sensors themselves."""

from fastapi import APIRouter

from ..deps import CurrentDevice, Db
from ..schemas import (
    BatchIn,
    BatchOut,
    DeviceConfigOut,
)
from ..services import devices, telemetry

router = APIRouter(prefix="/telemetry", tags=["Телеметрія"])


@router.post(
    "/batch",
    response_model=BatchOut,
    summary="Прийняти пакет подій і вимірів",
    description=(
        "Повторне надсилання того самого пакета безпечне. "
        "Одна термінова подія — це пакет з одного запису."
    ),
)
def ingest(data: BatchIn, device: CurrentDevice, db: Db):
    result = telemetry.ingest(db, device, data)
    db.commit()
    return result


@router.get("/config", response_model=DeviceConfigOut, summary="Чинні налаштування пристрою")
def get_config(device: CurrentDevice):
    return devices.config_of(device)
