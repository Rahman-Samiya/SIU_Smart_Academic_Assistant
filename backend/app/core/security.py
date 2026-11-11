"""Password hashing (bcrypt) and JWT helpers.

Tokens:
  access  - short-lived (ACCESS_TOKEN_MINUTES), sent as `Authorization: Bearer`.
  refresh - long-lived (REFRESH_TOKEN_DAYS), kept in an httpOnly cookie, single use:
            each refresh revokes the old token (rotation). Its `jti` is stored in
            the refresh_tokens table so it can be revoked on logout.
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import bcrypt
import jwt

from app.core.config import get_settings

TokenType = Literal["access", "refresh"]

# Used to keep login timing the same whether or not the email exists.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equaliser", bcrypt.gensalt(rounds=12)).decode()


class TokenError(Exception):
    """Raised for any invalid, expired or wrong-type token."""


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str | None) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), (hashed or _DUMMY_HASH).encode("utf-8")) and hashed is not None
    except ValueError:
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_token(user_id: int, token_type: TokenType, role: str | None = None) -> tuple[str, str, datetime]:
    """Return (encoded token, jti, expiry as naive UTC)."""
    s = get_settings()
    lifetime = (
        timedelta(minutes=s.access_token_minutes) if token_type == "access" else timedelta(days=s.refresh_token_days)
    )
    issued = _now()
    expires = issued + lifetime
    jti = secrets.token_hex(16)
    payload: dict[str, Any] = {"sub": str(user_id), "type": token_type, "jti": jti, "iat": issued, "exp": expires}
    if role:
        payload["role"] = role
    token = jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)
    return token, jti, expires.replace(tzinfo=None)


def decode_token(token: str, expected_type: TokenType) -> dict[str, Any]:
    s = get_settings()
    try:
        payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm], options={"require": ["exp", "sub"]})
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid token") from exc
    if payload.get("type") != expected_type:
        raise TokenError("Wrong token type")
    return payload
