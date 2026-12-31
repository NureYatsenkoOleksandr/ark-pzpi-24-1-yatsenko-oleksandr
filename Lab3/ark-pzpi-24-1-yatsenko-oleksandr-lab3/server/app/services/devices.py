"""Registration, configuration and assignment of sensors."""

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..errors import conflict, not_found
from ..models import Device, DeviceBinding, Shipment, ShipmentStatus, User, utcnow
from ..security import new_device_key
from .audit import audit
from .shipments import lock_shipment

CONFIG_FIELDS = {"shock_report_g", "temp_period_s", "upload_period_s", "low_battery_pct"}
MIN_REPORT_G = 1.5
MAX_REPORT_G = 16.0
# The device reports shocks from 70% of the limit. Weaker shocks are visible in the history
# but do not count as violations.
REPORT_SHARE_OF_LIMIT = 0.7


def register(db: Session, user: User, serial: str) -> tuple[Device, str]:
    """Create a device and return it with its key, which is never shown again."""
    if db.scalar(select(Device.id).where(Device.serial == serial)):
        raise conflict("serial_taken", "Пристрій із таким номером уже є")
    key, key_hash = new_device_key()
    device = Device(serial=serial, key_hash=key_hash)
    db.add(device)
    db.flush()
    audit(db, user, "device.create", "device", device.id)
    return device, key


def update(db: Session, user: User, device_id: int, changes: dict) -> Device:
    device = _lock_device(db, device_id)
    for field, value in changes.items():
        setattr(device, field, value)
    if CONFIG_FIELDS & changes.keys():
        # The device receives the new version in the reply to its next batch.
        device.config_version += 1
    audit(db, user, "device.update", "device", device_id, **changes)
    return device


def rotate_key(db: Session, user: User, device_id: int) -> tuple[Device, str]:
    device = _lock_device(db, device_id)
    key, device.key_hash = new_device_key()
    audit(db, user, "device.rotate_key", "device", device_id)
    return device, key


def bind(db: Session, user: User, device_id: int, shipment_id: int) -> DeviceBinding:
    device = _lock_device(db, device_id)
    if not device.is_active:
        raise not_found("Пристрій")
    shipment = lock_shipment(db, shipment_id)
    if shipment.status in (ShipmentStatus.delivered, ShipmentStatus.cancelled):
        raise conflict("finished", "Відправлення вже завершено")
    _ensure_both_free(db, device_id, shipment_id)

    binding = DeviceBinding(device_id=device_id, shipment_id=shipment_id, bound_at=utcnow())
    db.add(binding)
    _adjust_report_threshold(device, shipment)
    audit(db, user, "device.bind", "device", device_id, shipment_id=shipment_id)
    db.flush()
    return binding


def unbind(db: Session, user: User, device_id: int) -> DeviceBinding:
    query = select(DeviceBinding).where(
        DeviceBinding.device_id == device_id, DeviceBinding.unbound_at.is_(None)
    )
    binding = db.scalar(query.with_for_update())
    if not binding:
        raise conflict("not_bound", "Пристрій не прив'язано до посилки")
    binding.unbound_at = utcnow()
    audit(db, user, "device.unbind", "device", device_id, shipment_id=binding.shipment_id)
    return binding


def release_from_shipment(db: Session, shipment_id: int, moment: datetime) -> None:
    """Close the active binding of a delivered shipment, if there is one."""
    binding = db.scalar(
        select(DeviceBinding).where(
            DeviceBinding.shipment_id == shipment_id, DeviceBinding.unbound_at.is_(None)
        )
    )
    if binding:
        binding.unbound_at = moment


def list_bindings(db: Session, device_id: int) -> list[DeviceBinding]:
    query = select(DeviceBinding).where(DeviceBinding.device_id == device_id)
    return list(db.scalars(query.order_by(DeviceBinding.id)))


def config_of(device: Device) -> dict:
    return {
        "version": device.config_version,
        "shock_report_g": device.shock_report_g,
        "temp_period_s": device.temp_period_s,
        "upload_period_s": device.upload_period_s,
        "low_battery_pct": device.low_battery_pct,
    }


def _lock_device(db: Session, device_id: int) -> Device:
    device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
    if not device:
        raise not_found("Пристрій")
    return device


def _ensure_both_free(db: Session, device_id: int, shipment_id: int) -> None:
    busy = db.scalar(
        select(DeviceBinding.id).where(
            DeviceBinding.unbound_at.is_(None),
            or_(
                DeviceBinding.device_id == device_id,
                DeviceBinding.shipment_id == shipment_id,
            ),
        )
    )
    if busy:
        raise conflict("already_bound", "Пристрій або посилка вже мають чинну прив'язку")


def _adjust_report_threshold(device: Device, shipment: Shipment) -> None:
    desired = shipment.shock_limit_g * REPORT_SHARE_OF_LIMIT
    threshold = round(min(MAX_REPORT_G, max(MIN_REPORT_G, desired)), 2)
    if threshold != device.shock_report_g:
        device.shock_report_g = threshold
        device.config_version += 1
