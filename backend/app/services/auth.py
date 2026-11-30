from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.db.session import get_db
from app.models.manuscript_collaboration import User, UserSession
from app.schemas.auth import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthSessionResponse,
    AuthStatusResponse,
    AuthUserSummary,
    UserPreferences,
    UserPreferencesUpdate,
)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def hash_password(password: str) -> str:
    """Hash a password with per-user salt using stdlib scrypt."""
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return f"scrypt${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$", 2)
    if len(parts) != 3:
        return False
    _, salt, expected_hex = parts
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return hmac.compare_digest(digest.hex(), expected_hex)


def _hash_token(raw_token: str, settings: Settings) -> str:
    return hmac.new(
        settings.session_secret.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def _user_summary(user: User) -> AuthUserSummary:
    prefs = UserPreferences(**(user.preferences_json or {}))
    return AuthUserSummary(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        preferences=prefs,
    )


def _issue_session(db: Session, settings: Settings, user: User) -> AuthSessionResponse:
    now = utc_now()
    raw_token = f"rp_{secrets.token_urlsafe(32)}"
    expires_at = now + timedelta(hours=settings.session_ttl_hours)
    sess = UserSession(
        user_id=user.id,
        token_hash=_hash_token(raw_token, settings),
        expires_at=expires_at,
        created_at=now,
    )
    db.add(sess)
    db.commit()
    return AuthSessionResponse(
        token=raw_token,
        expires_at=expires_at,
        user=_user_summary(user),
    )


def register_user(
    db: Session, settings: Settings, payload: AuthRegisterRequest
) -> AuthSessionResponse:
    email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise AppError("duplicate_email", f"An account for '{email}' already exists.", 409)
    now = utc_now()
    user = User(
        display_name=payload.display_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        preferences_json=UserPreferences().model_dump(),
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _issue_session(db, settings, user)


def login_user(db: Session, settings: Settings, payload: AuthLoginRequest) -> AuthSessionResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError("invalid_credentials", "Invalid email or password.", 401)
    return _issue_session(db, settings, user)


def resolve_session_from_header(
    db: Session, settings: Settings, authorization: str | None
) -> tuple[User, UserSession] | None:
    token = _extract_bearer(authorization)
    if not token:
        return None
    token_hash = _hash_token(token, settings)
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if sess is None or sess.revoked_at is not None:
        raise AppError("invalid_session", "Session token is invalid or has been revoked.", 401)
    if _as_utc(sess.expires_at) <= utc_now():
        raise AppError("session_expired", "Session token has expired. Please sign in again.", 401)
    user = db.get(User, sess.user_id)
    if user is None:
        raise AppError("invalid_session", "Session owner no longer exists.", 401)
    return user, sess


def logout_session(db: Session, settings: Settings, authorization: str | None) -> None:
    resolved = resolve_session_from_header(db, settings, authorization)
    if resolved is None:
        return
    _, sess = resolved
    sess.revoked_at = utc_now()
    db.commit()


def auth_status(
    db: Session, settings: Settings, authorization: str | None
) -> AuthStatusResponse:
    try:
        resolved = resolve_session_from_header(db, settings, authorization)
    except AppError:
        resolved = None
    if resolved is None:
        return AuthStatusResponse(auth_required=settings.auth_required, authenticated=False, user=None)
    user, _ = resolved
    return AuthStatusResponse(
        auth_required=settings.auth_required,
        authenticated=True,
        user=_user_summary(user),
    )


def _resolve_target_user_for_prefs(
    db: Session,
    settings: Settings,
    authorization: str | None,
    x_user_id: str | None,
) -> User:
    resolved = resolve_session_from_header(db, settings, authorization)
    if resolved is not None:
        return resolved[0]
    if settings.auth_required:
        raise AppError("auth_required", "Authentication session token is required.", 401)
    if x_user_id:
        user = db.get(User, x_user_id)
        if user is None:
            raise AppError("user_not_found", f"User '{x_user_id}' was not found.", 404)
        return user
    # Local single-user default profile (auto-created if none exist)
    local_user = db.scalar(select(User).order_by(User.created_at.asc()))
    if local_user is None:
        now = utc_now()
        local_user = User(
            display_name="Local Researcher",
            email=None,
            preferences_json=UserPreferences().model_dump(),
            created_at=now,
            updated_at=now,
        )
        db.add(local_user)
        db.commit()
        db.refresh(local_user)
    return local_user


def get_user_preferences(
    db: Session,
    settings: Settings,
    authorization: str | None,
    x_user_id: str | None,
) -> UserPreferences:
    user = _resolve_target_user_for_prefs(db, settings, authorization, x_user_id)
    return UserPreferences(**(user.preferences_json or {}))


def update_user_preferences(
    db: Session,
    settings: Settings,
    authorization: str | None,
    x_user_id: str | None,
    payload: UserPreferencesUpdate,
) -> UserPreferences:
    user = _resolve_target_user_for_prefs(db, settings, authorization, x_user_id)
    current = UserPreferences(**(user.preferences_json or {})).model_dump()
    patch = payload.model_dump(exclude_unset=True)
    for key, val in patch.items():
        current[key] = val
    validated = UserPreferences(**current)
    user.preferences_json = validated.model_dump()
    user.updated_at = utc_now()
    db.commit()
    return validated


def enforce_optional_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> str | None:
    """FastAPI dependency enforcing Bearer auth when RESEARCHPILOT_AUTH_REQUIRED=true."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    resolved = resolve_session_from_header(db, settings, authorization)
    if resolved is not None:
        request.state.authenticated_user_id = resolved[0].id
        return resolved[0].id
    if settings.auth_required:
        raise AppError(
            "auth_required",
            "Sign in required (RESEARCHPILOT_AUTH_REQUIRED is enabled).",
            401,
        )
    return None


def resolve_acting_user_id(
    request: Request,
    x_user_id: str | None = Header(default=None),
) -> str | None:
    """Prefer verified Bearer session identity over raw X-User-Id header to block spoofing."""
    authed = getattr(request.state, "authenticated_user_id", None)
    if authed:
        return str(authed)
    return x_user_id
