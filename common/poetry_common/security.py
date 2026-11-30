from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import hashlib
import secrets
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .config import get_env, get_int

_password_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(user_id: str, username: str) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": user_id,
        "username": username,
        "iss": get_env("JWT_ISSUER", "social-poetry-platform"),
        "aud": get_env("JWT_AUDIENCE", "social-poetry-api"),
        "iat": now,
        "exp": now + timedelta(minutes=get_int("JWT_ACCESS_MINUTES", 30)),
    }
    return jwt.encode(claims, get_env("JWT_SECRET"), algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        get_env("JWT_SECRET"),
        algorithms=["HS256"],
        issuer=get_env("JWT_ISSUER", "social-poetry-platform"),
        audience=get_env("JWT_AUDIENCE", "social-poetry-api"),
        options={"require": ["sub", "exp", "iat", "iss", "aud"]},
    )


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict[str, str]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Login diperlukan.")
    try:
        claims = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token tidak valid atau kedaluwarsa.") from exc
    return {"user_id": str(claims["sub"]), "username": str(claims.get("username", ""))}


def create_refresh_token() -> str:
    """Create a high-entropy opaque refresh token for the identity service."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
