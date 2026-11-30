from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.manuscript_collaboration import ProjectMember, User
from app.schemas.release4 import (
    ProjectMemberAdd,
    ProjectMemberResponse,
    ProjectMemberUpdate,
    UserCreate,
    UserResponse,
)
from app.services.projects import get_project_or_404


def list_users(db: Session) -> list[UserResponse]:
    rows = list(db.scalars(select(User).order_by(User.created_at.asc())))
    return [UserResponse.model_validate(u) for u in rows]


def create_user(db: Session, payload: UserCreate) -> UserResponse:
    email = (payload.email or "").strip().lower() or None
    if email:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None:
            raise AppError("duplicate_email", f"A user with email '{email}' already exists.", 409)
    now = utc_now()
    user = User(
        display_name=payload.display_name.strip(),
        email=email,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


def _serialize_member(db: Session, rec: ProjectMember) -> ProjectMemberResponse:
    user = db.get(User, rec.user_id)
    return ProjectMemberResponse(
        id=rec.id,
        project_id=rec.project_id,
        user_id=rec.user_id,
        display_name=user.display_name if user else rec.user_id,
        email=user.email if user else None,
        role=rec.role,  # type: ignore[arg-type]
        created_at=rec.created_at,
    )


def list_project_members(db: Session, project_id: str) -> list[ProjectMemberResponse]:
    get_project_or_404(db, project_id)
    rows = list(
        db.scalars(
            select(ProjectMember)
            .where(ProjectMember.project_id == project_id)
            .order_by(ProjectMember.created_at.asc())
        )
    )
    return [_serialize_member(db, r) for r in rows]


def add_project_member(
    db: Session, project_id: str, payload: ProjectMemberAdd
) -> ProjectMemberResponse:
    project = get_project_or_404(db, project_id)
    user = db.get(User, payload.user_id)
    if user is None:
        raise AppError("user_not_found", f"User '{payload.user_id}' was not found.", 404)

    existing = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == payload.user_id,
        )
    )
    if existing is not None:
        raise AppError(
            "member_already_exists",
            f"User '{user.display_name}' is already a member of this project.",
            409,
        )

    rec = ProjectMember(
        project_id=project_id,
        user_id=payload.user_id,
        role=payload.role,
        created_at=utc_now(),
    )
    if payload.role == "owner" and not project.owner_id:
        project.owner_id = user.id
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _serialize_member(db, rec)


def update_project_member(
    db: Session, project_id: str, user_id: str, payload: ProjectMemberUpdate
) -> ProjectMemberResponse:
    get_project_or_404(db, project_id)
    rec = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    )
    if rec is None:
        raise AppError("member_not_found", "Project membership was not found.", 404)
    rec.role = payload.role
    db.commit()
    db.refresh(rec)
    return _serialize_member(db, rec)


def remove_project_member(db: Session, project_id: str, user_id: str) -> None:
    get_project_or_404(db, project_id)
    rec = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    )
    if rec is None:
        raise AppError("member_not_found", "Project membership was not found.", 404)
    if rec.role == "owner":
        other_owners = (
            db.scalar(
                select(func.count(ProjectMember.id)).where(
                    ProjectMember.project_id == project_id,
                    ProjectMember.role == "owner",
                    ProjectMember.user_id != user_id,
                )
            )
            or 0
        )
        total_members = (
            db.scalar(
                select(func.count(ProjectMember.id)).where(
                    ProjectMember.project_id == project_id
                )
            )
            or 0
        )
        if total_members > 1 and other_owners == 0:
            raise AppError(
                "last_owner_required",
                "Assign another owner before removing the only owner of a shared project.",
                409,
            )
    db.delete(rec)
    db.commit()


def check_project_permission(
    db: Session,
    project_id: str,
    acting_user_id: str | None,
    *,
    require_write: bool,
) -> None:
    """Enforce project role checks when an acting collaborator identity is supplied."""
    if not acting_user_id:
        return
    project = get_project_or_404(db, project_id)
    user = db.get(User, acting_user_id)
    if user is None:
        raise AppError("user_not_found", f"Acting user '{acting_user_id}' was not found.", 404)

    if project.owner_id == acting_user_id:
        return

    member_count = (
        db.scalar(
            select(func.count(ProjectMember.id)).where(ProjectMember.project_id == project_id)
        )
        or 0
    )
    if member_count == 0:
        return

    membership = db.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == acting_user_id,
        )
    )
    if membership is None:
        raise AppError(
            "forbidden_not_project_member",
            "User is not a member of this shared project.",
            403,
        )
    if require_write and membership.role == "viewer":
        raise AppError(
            "forbidden_read_only_member",
            "Viewers have read-only access and cannot edit project resources.",
            403,
        )
