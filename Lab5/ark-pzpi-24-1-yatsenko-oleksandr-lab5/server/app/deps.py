from typing import Annotated

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .errors import DomainError, forbidden
from .models import Device, Role, User
from .security import read_token, verify_device_key

Db = Annotated[Session, Depends(get_db)]
bearer_scheme = HTTPBearer(auto_error=False)


def current_user(
    db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
) -> User:
    user_id = read_token(credentials.credentials) if credentials else None
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise DomainError(401, "unauthorized", "Потрібен дійсний токен доступу")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require(*roles: Role):
    """Allow the route only for these roles. An administrator may use every route."""

    def check_role(user: CurrentUser) -> User:
        if user.role is not Role.admin and user.role not in roles:
            raise forbidden()
        return user

    return Depends(check_role)


def current_device(
    db: Db, x_device_serial: Annotated[str, Header()], x_device_key: Annotated[str, Header()]
) -> Device:
    # The row lock puts parallel batches of the same device in order.
    device = db.scalar(select(Device).where(Device.serial == x_device_serial).with_for_update())
    if not device or not verify_device_key(x_device_key, device.key_hash) or not device.is_active:
        raise DomainError(401, "device_unauthorized", "Невідомий пристрій або хибний ключ")
    return device


CurrentDevice = Annotated[Device, Depends(current_device)]
