"""Accounts: registration, sign-in and administration."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import DomainError, conflict, invalid, not_found
from ..models import Carrier, Role, User, utcnow
from ..security import create_token, hash_secret, verify_secret
from .audit import audit

MAX_FAILED_LOGINS = 5
LOCK_PERIOD = timedelta(minutes=15)


def register_customer(db: Session, email: str, password: str, full_name: str) -> User:
    user = User(
        email=_free_email(db, email),
        full_name=full_name,
        password_hash=hash_secret(password),
        role=Role.customer,
    )
    db.add(user)
    db.flush()
    return user


def sign_in(db: Session, email: str, password: str) -> str:
    """Check the credentials and return an access token."""
    user = db.scalar(select(User).where(User.email == email.lower()).with_for_update())
    if user and user.locked_until and user.locked_until > utcnow():
        raise DomainError(429, "locked", "Забагато невдалих спроб, спробуйте пізніше")

    password_ok = verify_secret(password, user.password_hash if user else None)
    if user is None or not password_ok or not user.is_active:
        if user:
            _count_failed_login(db, user)
        raise DomainError(401, "bad_credentials", "Хибна адреса або пароль")

    _reset_lock(user)
    return create_token(user.id)


def change_password(db: Session, user: User, old_password: str, new_password: str) -> None:
    if not verify_secret(old_password, user.password_hash):
        raise invalid("bad_password", "Поточний пароль хибний")
    user.password_hash = hash_secret(new_password)
    audit(db, user, "auth.password", "user", user.id)


def create(db: Session, admin: User, data: dict) -> User:
    email = _free_email(db, data["email"])
    _check_carrier(db, data["role"], data["carrier_id"])
    user = User(
        email=email,
        full_name=data["full_name"],
        role=data["role"],
        carrier_id=data["carrier_id"],
        password_hash=hash_secret(data["password"]),
    )
    db.add(user)
    db.flush()
    audit(db, admin, "user.create", "user", user.id, role=user.role.value)
    return user


def update(db: Session, admin: User, user_id: int, changes: dict) -> User:
    # Locking all administrators stops two parallel requests from disabling the last one.
    db.scalars(
        select(User.id).where(User.role == Role.admin).order_by(User.id).with_for_update()
    ).all()
    user = db.get(User, user_id, populate_existing=True)
    if not user:
        raise not_found("Користувач")

    old_role, new_role = user.role, changes.get("role", user.role)
    new_values = {key: value for key, value in changes.items() if key != "password"}
    if new_role is not Role.operator:
        new_values.setdefault("carrier_id", None)
    _check_carrier(db, new_role, new_values.get("carrier_id", user.carrier_id))
    _ensure_admin_remains(db, user, new_role, changes.get("is_active", user.is_active))

    for field, value in new_values.items():
        setattr(user, field, value)
    if "password" in changes:
        user.password_hash = hash_secret(changes["password"])
        _reset_lock(user)
    audit(
        db,
        admin,
        "user.update",
        "user",
        user_id,
        old_role=old_role.value,
        new_role=new_role.value,
        fields=sorted(changes),
    )
    return user


def _free_email(db: Session, email: str) -> str:
    """Normalise the address and make sure that nobody uses it."""
    normalised = email.lower()
    if db.scalar(select(User.id).where(User.email == normalised)):
        raise conflict("email_taken", "Адресу вже зареєстровано")
    return normalised


def _count_failed_login(db: Session, user: User) -> None:
    user.failed_logins += 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.failed_logins = 0
        user.locked_until = utcnow() + LOCK_PERIOD
        audit(db, user, "auth.locked", "user", user.id)
    # The counter must survive the error response, which would otherwise roll it back.
    db.commit()


def _reset_lock(user: User) -> None:
    user.failed_logins = 0
    user.locked_until = None


def _check_carrier(db: Session, role: Role, carrier_id: int | None) -> None:
    if role is not Role.operator:
        if carrier_id is not None:
            raise invalid("carrier_forbidden", "Перевізника вказують лише для оператора")
        return
    if not carrier_id or not db.get(Carrier, carrier_id):
        raise invalid("carrier_required", "Операторові потрібен чинний перевізник")


def _ensure_admin_remains(db: Session, user: User, new_role: Role, stays_active: bool) -> None:
    is_active_admin = user.role is Role.admin and user.is_active
    keeps_access = new_role is Role.admin and stays_active
    if not is_active_admin or keeps_access:
        return
    active_admins = select(func.count()).where(User.role == Role.admin, User.is_active)
    if db.scalar(active_admins) == 1:
        raise conflict("last_admin", "Не можна вимкнути останнього адміністратора")
