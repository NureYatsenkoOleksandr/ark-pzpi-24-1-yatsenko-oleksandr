"""Closed sets of values used by the domain."""

from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    dispatcher = "dispatcher"
    operator = "operator"
    claims_agent = "claims_agent"
    customer = "customer"


class PointKind(StrEnum):
    branch = "branch"
    hub = "hub"
    locker = "locker"
    courier = "courier"


class ShipmentStatus(StrEnum):
    created = "created"
    sealed = "sealed"
    in_transit = "in_transit"
    delivered = "delivered"
    cancelled = "cancelled"


class SealStatus(StrEnum):
    active = "active"
    removed = "removed"
    broken = "broken"


class HandoffKind(StrEnum):
    pickup = "pickup"
    transfer = "transfer"
    delivery = "delivery"


class HandoffStatus(StrEnum):
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"
    cancelled = "cancelled"


class EventKind(StrEnum):
    shock = "shock"
    open = "open"
    close = "close"
    low_battery = "low_battery"
    boot = "boot"


class ViolationKind(StrEnum):
    shock = "shock"
    temperature = "temperature"
    opening = "opening"
    seal = "seal"


class Severity(StrEnum):
    minor = "minor"
    major = "major"
    critical = "critical"

    @property
    def rank(self) -> int:
        return ("minor", "major", "critical").index(self.value)


class ViolationStatus(StrEnum):
    detected = "detected"
    confirmed = "confirmed"
    dismissed = "dismissed"


class ClaimStatus(StrEnum):
    submitted = "submitted"
    under_review = "under_review"
    approved = "approved"
    rejected = "rejected"
    withdrawn = "withdrawn"


class ActStatus(StrEnum):
    draft = "draft"
    approved = "approved"
    rejected = "rejected"
