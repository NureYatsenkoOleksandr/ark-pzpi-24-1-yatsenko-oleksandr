"""Devices and sensor data."""

from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..models import (
    EventKind,
)
from .base import Celsius, In, Out, Patch


class DeviceIn(In):
    serial: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z0-9-]{4,32}$")]


class DevicePatch(Patch):
    is_active: bool | None = None
    shock_report_g: float | None = Field(None, ge=1.5, le=16)
    temp_period_s: int | None = Field(None, ge=10, le=3600)
    upload_period_s: int | None = Field(None, ge=30, le=86400)
    low_battery_pct: int | None = Field(None, ge=5, le=50)


class DeviceOut(Out):
    id: int
    serial: str
    is_active: bool
    firmware: str | None
    battery_pct: int | None
    last_seen_at: datetime | None
    config_version: int
    applied_config_version: int
    shock_report_g: float
    temp_period_s: int
    upload_period_s: int
    low_battery_pct: int


class DeviceCreated(DeviceOut):
    key: str = Field(description="Показується один раз; записується у пристрій через BLE")


class BindIn(In):
    shipment_id: int


class BindingOut(Out):
    id: int
    device_id: int
    shipment_id: int
    bound_at: datetime
    unbound_at: datetime | None


class EventIn(In):
    seq: int = Field(ge=1, le=2**32 - 1)
    kind: EventKind
    ts: int | None = Field(
        None, ge=0, le=2**32 - 1, description="Unix-час; null, якщо годинник не синхронізовано"
    )
    peak_g: float | None = Field(None, ge=0, le=64)
    duration_ms: int | None = Field(None, ge=0, le=65535)

    @model_validator(mode="after")
    def check_shock_has_peak(self):
        if self.kind is EventKind.shock and self.peak_g is None:
            raise ValueError("для удару потрібне peak_g")
        return self


class ReadingIn(In):
    seq: int = Field(ge=1, le=2**32 - 1)
    ts: int | None = Field(None, ge=0, le=2**32 - 1)
    celsius: Celsius


class BatchIn(In):
    log_id: int = Field(ge=1, le=2**32 - 1, description="Випадковий ідентифікатор буфера пристрою")
    firmware: str = Field(max_length=20)
    config_version: int = Field(ge=0)
    battery_pct: int = Field(ge=0, le=100)
    events: list[EventIn] = Field(default=[], max_length=100)
    readings: list[ReadingIn] = Field(default=[], max_length=200)

    @field_validator("events", "readings")
    @classmethod
    def check_unique_seq(cls, items):
        if len({i.seq for i in items}) != len(items):
            raise ValueError("номери seq у пакеті повторюються")
        return items


class DeviceConfigOut(BaseModel):
    version: int
    shock_report_g: float
    temp_period_s: int
    upload_period_s: int
    low_battery_pct: int


class BatchOut(BaseModel):
    accepted: int
    duplicates: int
    server_time: int
    config: DeviceConfigOut | None


class EventOut(Out):
    id: int
    kind: EventKind
    occurred_at: datetime
    time_estimated: bool
    peak_g: float | None
    duration_ms: int | None


class ReadingOut(Out):
    id: int
    measured_at: datetime
    time_estimated: bool
    celsius: float
