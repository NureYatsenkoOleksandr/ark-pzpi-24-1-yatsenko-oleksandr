"""Settings, audit log and statistics."""

from datetime import date, datetime

from pydantic import (
    BaseModel,
)

from ..models import (
    ViolationKind,
)
from .base import In, Out


class SettingOut(BaseModel):
    key: str
    value: float
    default: float
    min: float
    max: float
    description: str


class SettingIn(In):
    value: float


class AuditOut(Out):
    id: int
    at: datetime
    user_id: int | None
    action: str
    entity: str
    entity_id: int | None
    details: dict


class CarrierStats(BaseModel):
    carrier_id: int
    carrier: str
    accepted: int
    violations: int
    confirmed: int
    critical: int
    per_100_accepted: float | None


class DailyStats(BaseModel):
    day: date
    kind: ViolationKind
    total: int
    confirmed: int
    max_peak: float | None
