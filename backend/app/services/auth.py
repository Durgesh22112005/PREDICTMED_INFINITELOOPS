"""Registration, credential verification, and revocable JWT creation."""

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import encode_access_token, get_jwt_secret, hash_password, new_session_claims, verify_password
from app.models.enums import UserRole
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.users import LoginRequest, UserCreate
from app.services.audit import write_audit

def register_user(db: Session, details: UserCreate, role: UserRole = UserRole.CARE_MANAGER) -> User:
    user = User(
        full_name=details.full_name.strip(),
        email=str(details.email).casefold(),
        password_hash=hash_password(details.password),
        role=role,
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        write_audit(db, actor=user, action="user.registered", entity_type="user", entity_id=user.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    db.refresh(user)
    return user


def login_user(db: Session, credentials: LoginRequest) -> tuple[str, int, User]:
    # Fail before creating a session if the local deployment has not supplied its secret.
    get_jwt_secret()
    user = db.scalar(select(User).where(User.email == str(credentials.email).casefold()))
    if user is None or not verify_password(credentials.password, user.password_hash) or not user.is_active:
        write_audit(db, actor=user, action="auth.login_failed", entity_type="user" if user else "authentication",
                    entity_id=user.id if user else "unknown", metadata={"reason": "invalid_credentials_or_inactive"})
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims, expires_at = new_session_claims(str(user.id), user.auth_version)
    token = encode_access_token(claims)
    db.add(UserSession(user_id=user.id, jti=claims["jti"], expires_at=expires_at))
    write_audit(db, actor=user, action="auth.login", entity_type="user", entity_id=user.id)
    db.commit()
    return token, get_settings().jwt_access_token_minutes * 60, user


def logout_session(db: Session, user: User, session: UserSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        write_audit(db, actor=user, action="auth.logout", entity_type="user_session", entity_id=session.id)
        db.commit()
