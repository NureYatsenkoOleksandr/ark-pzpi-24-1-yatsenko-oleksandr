"""Shipments, seals, handoffs and the journal."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from ..models import (
    HandoffKind,
    HandoffStatus,
    SealStatus,
    ShipmentStatus,
)
from .base import Celsius, In, Money, Name, Out, Patch, SealCode, Text255, Text500


class ShipmentIn(In):
    sender_id: int | None = Field(None, description="Обов'язково, якщо створює диспетчер")
    recipient_name: Name
    recipient_phone: str = Field(pattern=r"^\+\d{10,15}$", examples=["+380501112233"])
    recipient_email: EmailStr | None = None
    origin_point_id: int
    destination_point_id: int
    description: Text255
    weight_g: int = Field(gt=0, le=1_000_000)
    declared_value: Money = Field(ge=0)
    shock_limit_g: float = Field(5, ge=2, le=16)
    temp_min_c: Celsius = -20
    temp_max_c: Celsius = 40

    @model_validator(mode="after")
    def check_temperature_range(self):
        if self.temp_min_c >= self.temp_max_c:
            raise ValueError("temp_min_c має бути меншим за temp_max_c")
        return self


class ShipmentPatch(Patch):
    recipient_name: Name | None = None
    recipient_phone: str | None = Field(None, pattern=r"^\+\d{10,15}$")
    description: Text255 | None = None
    weight_g: int | None = Field(None, gt=0, le=1_000_000)
    declared_value: Money | None = Field(None, ge=0)
    shock_limit_g: float | None = Field(None, ge=2, le=16)
    temp_min_c: Celsius | None = None
    temp_max_c: Celsius | None = None


class ShipmentOut(Out):
    id: int
    tracking_code: str
    status: ShipmentStatus
    sender_id: int
    recipient_id: int | None
    recipient_name: str
    recipient_phone: str
    origin_point_id: int
    destination_point_id: int
    description: str
    weight_g: int
    declared_value: Decimal
    shock_limit_g: float
    temp_min_c: float
    temp_max_c: float
    current_carrier_id: int | None
    created_at: datetime
    delivered_at: datetime | None
    archived_at: datetime | None


class ShipmentCreated(ShipmentOut):
    delivery_pin: str = Field(
        description="Показується один раз; відправник передає його отримувачу"
    )


class SealIn(In):
    code: SealCode


class SealRemoveIn(In):
    basis: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=255)
    ] = Field(description="Підстава: номер акта огляду або причина перепакування")


class SealOut(Out):
    id: int
    code: str
    status: SealStatus
    applied_by_id: int
    applied_at: datetime
    removed_at: datetime | None
    removal_basis: str | None


class HandoffIn(In):
    to_carrier_id: int
    point_id: int


class HandoffAccept(In):
    seal_code_observed: SealCode
    seal_intact: bool
    note: Text500 | None = None


class DeliverIn(HandoffAccept):
    pin: str = Field(pattern=r"^\d{6}$")


class HandoffOut(Out):
    id: int
    shipment_id: int
    kind: HandoffKind
    status: HandoffStatus
    from_carrier_id: int | None
    to_carrier_id: int | None
    point_id: int
    initiated_by_id: int
    initiated_at: datetime
    resolved_by_id: int | None
    resolved_at: datetime | None
    seal_code_observed: str | None
    seal_intact: bool | None
    note: str | None


class JournalOut(Out):
    seq: int
    action: str
    actor_id: int
    payload: dict
    created_at: datetime
    prev_hash: str
    hash: str


class JournalPage(BaseModel):
    items: list[JournalOut]
    valid: bool
    first_broken_seq: int | None
