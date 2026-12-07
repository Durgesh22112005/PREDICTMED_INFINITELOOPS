"""User profile and administrator account-management endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.models.user_session import UserSession
from app.schemas.users import AdminUserCreate, UserRead, UserRoleUpdate, UserStatusUpdate, UserUpdate
from app.services.audit import write_audit
from app.services.auth import register_user

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require_roles(UserRole.ADMIN)


@router.get("/me", response_model=UserRead)
def get_profile(user: User = Depends(get_current_user)) -> UserRead:
    return user


@router.patch("/me", response_model=UserRead)
def update_profile(
    changes: UserUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> UserRead:
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(user, field, str(value).casefold() if field == "email" else value.strip() if isinstance(value, str) else value)
    try:
        write_audit(db, actor=user, action="user.profile_updated", entity_type="user", entity_id=user.id)
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email is already in use") from exc
    return user


@router.get("", response_model=list[UserRead], dependencies=[Depends(admin_only)])
def list_users(
    offset: int = Query(default=0, ge=0, le=100_000),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[UserRead]:
    return list(db.scalars(select(User).order_by(User.created_at.desc()).offset(offset).limit(limit)))


@router.post("", response_model=UserRead, status_code=201)
def create_user(
    details: AdminUserCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
) -> UserRead:
    created = register_user(db, details, role=details.role)
    write_audit(db, actor=actor, action="user.created_by_admin", entity_type="user", entity_id=created.id)
    db.commit()
    return created


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(admin_only),
) -> UserRead:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch("/{user_id}/role", response_model=UserRead)
def update_user_role(
    user_id: UUID,
    changes: UserRoleUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
) -> UserRead:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == actor.id and changes.role != UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="An administrator cannot demote their own account")
    if user.is_active and user.role == UserRole.ADMIN and changes.role != UserRole.ADMIN:
        active_admins = db.scalar(select(func.count()).select_from(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))) or 0
        if active_admins <= 1:
            raise HTTPException(status_code=409, detail="Cannot demote the last active administrator")
    user.role = changes.role
    write_audit(db, actor=actor, action="user.role_changed", entity_type="user", entity_id=user.id)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}/status", response_model=UserRead)
def update_user_status(
    user_id: UUID,
    changes: UserStatusUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(admin_only),
) -> UserRead:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == actor.id and not changes.is_active:
        raise HTTPException(status_code=400, detail="An administrator cannot deactivate their own account")
    if user.is_active and not changes.is_active and user.role == UserRole.ADMIN:
        active_admins = db.scalar(select(func.count()).select_from(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))) or 0
        if active_admins <= 1:
            raise HTTPException(status_code=409, detail="Cannot deactivate the last active administrator")
    user.is_active = changes.is_active
    if not user.is_active:
        for session in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
            session.revoked_at = func.now()
    write_audit(db, actor=actor, action="user.status_changed", entity_type="user", entity_id=user.id)
    db.commit()
    db.refresh(user)
    return user
