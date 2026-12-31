"""Shipments, seals, handoffs and the custody journal."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, enum_col, utcnow
from .enums import HandoffKind, HandoffStatus, SealStatus, ShipmentStatus
from .parties import HandoffPoint

if TYPE_CHECKING:
    from .claims import Violation


class Shipment(Base):
    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("temp_min_c < temp_max_c", name="temp_range"),
        CheckConstraint("shock_limit_g > 0", name="shock_positive"),
        CheckConstraint("declared_value >= 0", name="value_nonnegative"),
        CheckConstraint(
            "(status = 'delivered') = (delivered_at IS NOT NULL)", name="delivered_has_time"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    tracking_code: Mapped[str] = mapped_column(String(20), unique=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    recipient_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_phone: Mapped[str] = mapped_column(String(20))
    origin_point_id: Mapped[int] = mapped_column(ForeignKey("handoff_points.id"))
    destination_point_id: Mapped[int] = mapped_column(ForeignKey("handoff_points.id"))
    description: Mapped[str] = mapped_column(String(255))
    weight_g: Mapped[int]
    declared_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    shock_limit_g: Mapped[float]
    temp_min_c: Mapped[float]
    temp_max_c: Mapped[float]
    status: Mapped[ShipmentStatus] = mapped_column(
        enum_col(ShipmentStatus, "status"), default=ShipmentStatus.created, index=True
    )
    # Derived from accepted handoffs; stored to find parcels by their holder quickly.
    current_carrier_id: Mapped[int | None] = mapped_column(ForeignKey("carriers.id"), index=True)
    delivery_pin_hash: Mapped[str] = mapped_column(String(255))
    pin_attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    delivered_at: Mapped[datetime | None]
    archived_at: Mapped[datetime | None]

    seals: Mapped[list["Seal"]] = relationship(
        order_by="Seal.applied_at", back_populates="shipment"
    )
    handoffs: Mapped[list["Handoff"]] = relationship(
        order_by="Handoff.id", back_populates="shipment"
    )
    violations: Mapped[list["Violation"]] = relationship(order_by="Violation.started_at")


class Seal(Base):
    __tablename__ = "seals"
    __table_args__ = (
        Index(
            "uq_seals_active_shipment",
            "shipment_id",
            unique=True,
            postgresql_where="status = 'active'",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[SealStatus] = mapped_column(
        enum_col(SealStatus, "status"), default=SealStatus.active
    )
    applied_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    applied_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    removed_at: Mapped[datetime | None]
    removal_basis: Mapped[str | None] = mapped_column(String(255))
    shipment: Mapped[Shipment] = relationship(back_populates="seals")


class Handoff(Base):
    __tablename__ = "handoffs"
    __table_args__ = (
        Index(
            "uq_handoffs_pending_shipment",
            "shipment_id",
            unique=True,
            postgresql_where="status = 'pending'",
        ),
        CheckConstraint("from_carrier_id IS DISTINCT FROM to_carrier_id", name="different_parties"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), index=True)
    kind: Mapped[HandoffKind] = mapped_column(enum_col(HandoffKind, "kind"))
    status: Mapped[HandoffStatus] = mapped_column(
        enum_col(HandoffStatus, "status"), default=HandoffStatus.pending
    )
    from_carrier_id: Mapped[int | None] = mapped_column(
        ForeignKey("carriers.id")
    )  # NULL: the sender
    to_carrier_id: Mapped[int | None] = mapped_column(
        ForeignKey("carriers.id")
    )  # NULL: the recipient
    point_id: Mapped[int] = mapped_column(ForeignKey("handoff_points.id"), index=True)
    initiated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    initiated_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None]
    seal_code_observed: Mapped[str | None] = mapped_column(String(32))
    seal_intact: Mapped[bool | None]
    note: Mapped[str | None] = mapped_column(String(500))
    shipment: Mapped[Shipment] = relationship(back_populates="handoffs")
    point: Mapped[HandoffPoint] = relationship()


class JournalEntry(Base):
    """Append-only journal. A trigger created by the migration forbids UPDATE and DELETE."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("shipment_id", "seq", name="uq_journal_entries_shipment_seq"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"))
    seq: Mapped[int]
    action: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    payload: Mapped[dict]
    created_at: Mapped[datetime]
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
