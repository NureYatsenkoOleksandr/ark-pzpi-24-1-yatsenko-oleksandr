import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from .config import get_settings
from .models import utcnow

_hasher = PasswordHasher()
# Checked when the account does not exist, so that response time does not reveal it.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_secret(value: str) -> str:
    return _hasher.hash(value)


def verify_secret(value: str, hashed: str | None) -> bool:
    try:
        return _hasher.verify(hashed or _DUMMY_HASH, value) and hashed is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_device_key() -> tuple[str, str]:
    """Return a key and its hash. SHA-256 is enough because the key has 256 random bits."""
    key = secrets.token_urlsafe(32)
    return key, sha256_hex(key)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def verify_device_key(key: str, key_hash: str) -> bool:
    return hmac.compare_digest(sha256_hex(key), key_hash)


def create_token(user_id: int) -> str:
    config = get_settings()
    now = utcnow()
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=config.access_token_minutes),
        },
        config.jwt_secret,
        algorithm="HS256",
    )


def read_token(token: str) -> int | None:
    try:
        return int(jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
