"""Violations, claims and violation acts."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Numeric,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, enum_col, utcnow
from .enums import ActStatus, ClaimStatus, Severity, ViolationKind, ViolationStatus
from .shipments import Shipment


class Violation(Base):
    __tablename__ = "violations"
    __table_args__ = (
        Index("ix_violations_carrier_started", "responsible_carrier_id", "started_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), index=True)
    kind: Mapped[ViolationKind] = mapped_column(enum_col(ViolationKind, "kind"))
    severity: Mapped[Severity] = mapped_column(enum_col(Severity, "severity"))
    status: Mapped[ViolationStatus] = mapped_column(
        enum_col(ViolationStatus, "status"), default=ViolationStatus.detected
    )
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    peak_value: Mapped[float | None]
    limit_value: Mapped[float | None]
    event_count: Mapped[int] = mapped_column(default=1)
    responsible_carrier_id: Mapped[int | None] = mapped_column(ForeignKey("carriers.id"))
    detected_at: Mapped[datetime] = mapped_column(default=utcnow)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    review_note: Mapped[str | None] = mapped_column(String(500))


claim_violations = Table(
    "claim_violations",
    Base.metadata,
    Column("claim_id", ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True),
    Column("violation_id", ForeignKey("violations.id"), primary_key=True),
)


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint("amount_claimed > 0", name="claimed_positive"),
        CheckConstraint(
            "amount_approved IS NULL OR amount_approved <= amount_claimed",
            name="approved_le_claimed",
        ),
        Index(
            "uq_claims_open_author",
            "shipment_id",
            "author_id",
            unique=True,
            postgresql_where="status IN ('submitted', 'under_review')",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[ClaimStatus] = mapped_column(
        enum_col(ClaimStatus, "status"), default=ClaimStatus.submitted
    )
    reason: Mapped[str] = mapped_column(Text)
    amount_claimed: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    amount_approved: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decision_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]
    violations: Mapped[list[Violation]] = relationship(
        secondary=claim_violations, order_by=Violation.started_at
    )
    shipment: Mapped[Shipment] = relationship()


class ActDraft(Base):
    __tablename__ = "act_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), index=True)
    status: Mapped[ActStatus] = mapped_column(
        enum_col(ActStatus, "status"), default=ActStatus.draft
    )
    source: Mapped[str] = mapped_column(String(16))  # llm | template
    model: Mapped[str | None] = mapped_column(String(80))
    fallback_reason: Mapped[str | None] = mapped_column(String(255))
    facts: Mapped[dict]
    body: Mapped[str] = mapped_column(Text)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
