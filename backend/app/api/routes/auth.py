from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.auth import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthSessionResponse,
    AuthStatusResponse,
    UserPreferences,
    UserPreferencesUpdate,
)
from app.services import auth as auth_service

router = APIRouter(tags=["auth-preferences"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/auth/me", response_model=AuthStatusResponse)
def auth_me_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> AuthStatusResponse:
    return auth_service.auth_status(db, _get_settings(request), authorization)


@router.post("/auth/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
def auth_register_endpoint(
    payload: AuthRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    return auth_service.register_user(db, _get_settings(request), payload)


@router.post("/auth/login", response_model=AuthSessionResponse)
def auth_login_endpoint(
    payload: AuthLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    return auth_service.login_user(db, _get_settings(request), payload)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def auth_logout_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Response:
    auth_service.logout_session(db, _get_settings(request), authorization)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/users/me/preferences", response_model=UserPreferences)
def get_my_preferences_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> UserPreferences:
    return auth_service.get_user_preferences(db, _get_settings(request), authorization, x_user_id)


@router.patch("/users/me/preferences", response_model=UserPreferences)
def update_my_preferences_endpoint(
    payload: UserPreferencesUpdate,
    request: Request,
    authorization: str | None = Header(default=None),
    x_user_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> UserPreferences:
    return auth_service.update_user_preferences(
        db, _get_settings(request), authorization, x_user_id, payload
    )
