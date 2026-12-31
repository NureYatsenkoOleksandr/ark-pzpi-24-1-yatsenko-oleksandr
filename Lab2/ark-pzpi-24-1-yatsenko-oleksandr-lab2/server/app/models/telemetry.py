"""Sensors and the data they send."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, enum_col, utcnow
from .enums import EventKind


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("battery_pct BETWEEN 0 AND 100", name="battery_range"),
        CheckConstraint("shock_report_g BETWEEN 1.5 AND 16", name="shock_report_range"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    serial: Mapped[str] = mapped_column(String(32), unique=True)
    key_hash: Mapped[str] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(default=True)
    firmware: Mapped[str | None] = mapped_column(String(20))
    battery_pct: Mapped[int | None]
    last_seen_at: Mapped[datetime | None]
    config_version: Mapped[int] = mapped_column(default=1)
    applied_config_version: Mapped[int] = mapped_column(default=0)
    shock_report_g: Mapped[float] = mapped_column(default=3.0)
    temp_period_s: Mapped[int] = mapped_column(default=300)
    upload_period_s: Mapped[int] = mapped_column(default=900)
    low_battery_pct: Mapped[int] = mapped_column(default=20)


class DeviceBinding(Base):
    """Period when a device was in a parcel. Late data is matched by the event time."""

    __tablename__ = "device_bindings"
    __table_args__ = (
        Index(
            "uq_device_bindings_active_device",
            "device_id",
            unique=True,
            postgresql_where="unbound_at IS NULL",
        ),
        Index(
            "uq_device_bindings_active_shipment",
            "shipment_id",
            unique=True,
            postgresql_where="unbound_at IS NULL",
        ),
        CheckConstraint("unbound_at IS NULL OR unbound_at >= bound_at", name="period_order"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shipments.id"), index=True)
    bound_at: Mapped[datetime] = mapped_column(default=utcnow)
    unbound_at: Mapped[datetime | None]


class TelemetryBatch(Base):
    __tablename__ = "telemetry_batches"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    received_at: Mapped[datetime] = mapped_column(default=utcnow)
    accepted: Mapped[int]
    duplicates: Mapped[int]


class TemperatureReading(Base):
    __tablename__ = "temperature_readings"
    __table_args__ = (
        UniqueConstraint("device_id", "log_id", "seq", name="uq_temperature_readings_device_seq"),
        Index("ix_temperature_readings_shipment_time", "shipment_id", "measured_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipments.id"))
    log_id: Mapped[int] = mapped_column(BigInteger)
    seq: Mapped[int] = mapped_column(BigInteger)
    measured_at: Mapped[datetime]
    time_estimated: Mapped[bool] = mapped_column(default=False)
    celsius: Mapped[float]


class SensorEvent(Base):
    __tablename__ = "sensor_events"
    __table_args__ = (
        UniqueConstraint("device_id", "log_id", "seq", name="uq_sensor_events_device_seq"),
        Index("ix_sensor_events_shipment_time", "shipment_id", "occurred_at"),
        CheckConstraint("kind <> 'shock' OR peak_g IS NOT NULL", name="shock_has_peak"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    shipment_id: Mapped[int | None] = mapped_column(ForeignKey("shipments.id"))
    log_id: Mapped[int] = mapped_column(BigInteger)
    seq: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[EventKind] = mapped_column(enum_col(EventKind, "kind"))
    occurred_at: Mapped[datetime]
    time_estimated: Mapped[bool] = mapped_column(default=False)
    peak_g: Mapped[float | None]
    duration_ms: Mapped[int | None]
