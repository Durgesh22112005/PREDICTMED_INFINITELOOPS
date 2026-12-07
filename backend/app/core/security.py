"""Password hashing and JWT session utilities."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

from app.core.config import get_settings

password_hasher = PasswordHash.recommended()
JWT_ISSUER = "predictmed-api"


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password, password_hash)
    except (PwdlibError, ValueError, TypeError):
        return False


def get_jwt_secret() -> str:
    secret = get_settings().jwt_secret_key
    if (
        not secret
        or len(secret) < 32
        or secret.casefold().startswith(("replace", "change-me", "changeme", "your-"))
    ):
        raise RuntimeError("JWT_SECRET_KEY must be configured with at least 32 characters")
    return secret


def new_session_claims(user_id: str, auth_version: int) -> tuple[dict, datetime]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.jwt_access_token_minutes)
    claims = {
        "sub": user_id,
        "ver": auth_version,
        "jti": str(uuid4()),
        "iss": JWT_ISSUER,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return claims, expires_at


def encode_access_token(claims: dict) -> str:
    return jwt.encode(claims, get_jwt_secret(), algorithm="HS256")
