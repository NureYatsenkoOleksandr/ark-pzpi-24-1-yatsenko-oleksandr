"""System settings that an administrator changes without restarting the server."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import invalid, not_found
from ..models import SystemSetting, User, utcnow
from .audit import audit


@dataclass(frozen=True)
class SettingSpec:
    default: float
    low: float
    high: float
    description: str


SPECS: dict[str, SettingSpec] = {
    "shock_merge_s": SettingSpec(
        60, 1, 3600, "Удари з меншим інтервалом об'єднуються в одне порушення, с"
    ),
    "shock_major_ratio": SettingSpec(
        1.5, 1.01, 10, "Перевищення межі удару, з якого порушення значне, разів"
    ),
    "shock_critical_ratio": SettingSpec(
        2.5, 1.02, 20, "Перевищення межі удару, з якого порушення критичне, разів"
    ),
    "temp_grace_s": SettingSpec(
        600, 0, 86400, "Мінімальна тривалість виходу температури за межі, с"
    ),
    "temp_gap_s": SettingSpec(
        3600, 60, 86400, "Пауза між вимірами, після якої епізод розривається, с"
    ),
    "temp_major_c": SettingSpec(2, 0.1, 50, "Відхилення температури, з якого порушення значне, °C"),
    "temp_critical_c": SettingSpec(
        5, 0.2, 80, "Відхилення температури, з якого порушення критичне, °C"
    ),
    "claim_window_days": SettingSpec(14, 1, 365, "Строк подання претензії після вручення, діб"),
    "comp_minor": SettingSpec(0.1, 0, 1, "Частка компенсації за незначне порушення"),
    "comp_major": SettingSpec(0.5, 0, 1, "Частка компенсації за значне порушення"),
    "comp_critical": SettingSpec(1, 0, 1, "Частка компенсації за критичне порушення"),
    "device_offline_min": SettingSpec(
        60, 1, 10080, "Мовчання пристрою, після якого він вважається недоступним, хв"
    ),
    "archive_after_days": SettingSpec(30, 0, 3650, "Вік врученого відправлення для архівації, діб"),
}


# In each pair the first value must not exceed the second one.
ORDERED_PAIRS = (
    ("shock_major_ratio", "shock_critical_ratio"),
    ("temp_major_c", "temp_critical_c"),
    ("comp_minor", "comp_major"),
    ("comp_major", "comp_critical"),
)


def get_all(db: Session) -> dict[str, float]:
    """Return every setting: the stored value or the default one."""
    stored = {setting.key: setting.value for setting in db.scalars(select(SystemSetting))}
    return {key: stored.get(key, spec.default) for key, spec in SPECS.items()}


def update(db: Session, user: User, key: str, value: float) -> None:
    spec = SPECS.get(key)
    if not spec:
        raise not_found("Параметр")
    if not spec.low <= value <= spec.high:
        raise invalid("out_of_range", f"{key}: допустимо від {spec.low} до {spec.high}")
    current = get_all(db)
    _check_order(current | {key: value})

    db.merge(SystemSetting(key=key, value=value, updated_by_id=user.id, updated_at=utcnow()))
    audit(db, user, "setting.update", "setting", None, key=key, old=current[key], new=value)
    db.flush()


def _check_order(values: dict[str, float]) -> None:
    for lower, upper in ORDERED_PAIRS:
        if values[lower] > values[upper]:
            raise invalid("inconsistent", f"{lower} не може перевищувати {upper}")
