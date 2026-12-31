"""ORM models. Each class maps to one PostgreSQL table."""

from .base import Base, enum_col, utcnow
from .claims import ActDraft, Claim, Violation, claim_violations
from .enums import (
    ActStatus,
    ClaimStatus,
    EventKind,
    HandoffKind,
    HandoffStatus,
    PointKind,
    Role,
    SealStatus,
    Severity,
    ShipmentStatus,
    ViolationKind,
    ViolationStatus,
)
from .parties import Carrier, HandoffPoint, User
from .shipments import Handoff, JournalEntry, Seal, Shipment
from .system import AuditLog, RouteArchive, SystemSetting, ViolationDaily
from .telemetry import Device, DeviceBinding, SensorEvent, TelemetryBatch, TemperatureReading

__all__ = [
    "ActDraft",
    "ActStatus",
    "AuditLog",
    "Base",
    "Carrier",
    "Claim",
    "ClaimStatus",
    "Device",
    "DeviceBinding",
    "EventKind",
    "Handoff",
    "HandoffKind",
    "HandoffPoint",
    "HandoffStatus",
    "JournalEntry",
    "PointKind",
    "Role",
    "RouteArchive",
    "Seal",
    "SealStatus",
    "SensorEvent",
    "Severity",
    "Shipment",
    "ShipmentStatus",
    "SystemSetting",
    "TelemetryBatch",
    "TemperatureReading",
    "User",
    "Violation",
    "ViolationDaily",
    "ViolationKind",
    "ViolationStatus",
    "claim_violations",
    "enum_col",
    "utcnow",
]
