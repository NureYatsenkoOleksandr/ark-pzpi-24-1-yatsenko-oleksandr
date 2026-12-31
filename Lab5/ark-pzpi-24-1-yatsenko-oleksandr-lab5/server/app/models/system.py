"""Aggregates, archive, settings and the audit log."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, enum_col, utcnow
from .enums import Severity, ViolationKind


class ViolationDaily(Base):
    """Daily totals recalculated by a batch job."""

    __tablename__ = "violation_daily"
    __table_args__ = (
        Index(
            "uq_violation_daily_key",
            "day",
            "carrier_id",
            "kind",
            "severity",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    carrier_id: Mapped[int | None] = mapped_column(ForeignKey("carriers.id"))
    kind: Mapped[ViolationKind] = mapped_column(enum_col(ViolationKind, "kind"))
    severity: Mapped[Severity] = mapped_column(enum_col(Severity, "severity"))
    total: Mapped[int]
    confirmed: Mapped[int]
    max_peak: Mapped[float | None] = mapped_column(Float)


class RouteArchive(Base):
    __tablename__ = "route_archives"
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), primary_key=True)
    archived_at: Mapped[datetime] = mapped_column(default=utcnow)
    sha256: Mapped[str] = mapped_column(String(64))
    passport: Mapped[dict]


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float]
    updated_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(48), index=True)
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict]
