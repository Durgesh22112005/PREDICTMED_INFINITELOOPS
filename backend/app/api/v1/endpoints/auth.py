"""Registration, login, current identity, and logout endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import AuthContext, get_current_auth
from app.core.database import get_db
from app.models.enums import UserRole
from app.schemas.users import LoginRequest, TokenResponse, UserCreate, UserRead
from app.services.auth import login_user, logout_session, register_user

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(details: UserCreate, db: Session = Depends(get_db)) -> UserRead:
    # Public registration never accepts a caller-selected role.
    return register_user(db, details, role=UserRole.CARE_MANAGER)


@router.post("/login", response_model=TokenResponse)
def login(details: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    token, expires_in, user = login_user(db, details)
    return TokenResponse(access_token=token, expires_in=expires_in, user=user)


@router.get("/me", response_model=UserRead)
def current_identity(auth: AuthContext = Depends(get_current_auth)) -> UserRead:
    return auth.user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth: AuthContext = Depends(get_current_auth), db: Session = Depends(get_db)) -> Response:
    logout_session(db, auth.user, auth.session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
