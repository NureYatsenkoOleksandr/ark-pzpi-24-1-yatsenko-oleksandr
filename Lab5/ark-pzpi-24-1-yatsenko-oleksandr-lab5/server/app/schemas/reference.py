"""Carriers and handoff points."""

from pydantic import (
    Field,
)

from ..models import (
    PointKind,
)
from .base import Code, In, Name, Out, Patch, Text255


class CarrierIn(In):
    code: Code
    name: Name


class CarrierPatch(Patch):
    name: Name | None = None
    is_active: bool | None = None


class CarrierOut(Out):
    id: int
    code: str
    name: str
    is_active: bool


class PointIn(In):
    code: Code
    name: Name
    kind: PointKind
    address: Text255
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class PointPatch(Patch):
    name: Name | None = None
    kind: PointKind | None = None
    address: Text255 | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    is_active: bool | None = None


class PointOut(Out):
    id: int
    code: str
    name: str
    kind: PointKind
    address: str
    lat: float
    lon: float
    is_active: bool
