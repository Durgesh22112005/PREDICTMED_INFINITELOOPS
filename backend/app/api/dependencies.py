"""Authentication context and role authorization dependencies."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import JWT_ISSUER, get_jwt_secret
from app.models.enums import UserRole
from app.models.user import User
from app.models.user_session import UserSession

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession


def get_current_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.casefold() != "bearer":
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials,
            get_jwt_secret(),
            algorithms=["HS256"],
            issuer=JWT_ISSUER,
            options={"require": ["sub", "jti", "ver", "iat", "exp", "iss"]},
        )
        user_id = UUID(claims["sub"])
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Authentication is not configured") from exc
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise unauthorized from exc

    session = db.scalar(
        select(UserSession).where(UserSession.jti == claims["jti"], UserSession.user_id == user_id)
    )
    user = db.get(User, user_id)
    if session is None or user is None or session.revoked_at is not None or not user.is_active:
        raise unauthorized
    expiry = session.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc) or claims["ver"] != user.auth_version:
        raise unauthorized
    return AuthContext(user=user, session=session)


def get_current_user(auth: AuthContext = Depends(get_current_auth)) -> User:
    return auth.user


def require_roles(*allowed_roles: UserRole) -> Callable:
    def role_dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return user

    return role_dependency
