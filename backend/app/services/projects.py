from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.document import Document
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.services.indexing import remove_project_from_index
from app.services.storage import delete_document_file


def list_projects(
    db: Session,
    *,
    status_filter: str = "active",
    search: str | None = None,
    owner_id: str | None = None,
) -> list[Project]:
    """Return projects ordered by most recently updated, filtered by status and search."""
    stmt = select(Project)
    if owner_id is not None:
        stmt = stmt.where(Project.owner_id == owner_id)
    if status_filter in {"active", "archived"}:
        stmt = stmt.where(Project.status == status_filter)
    elif status_filter != "all":
        raise AppError("invalid_filter", "status must be 'active', 'archived', or 'all'", 400)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Project.name.ilike(pattern),
                Project.description.ilike(pattern),
                Project.research_objective.ilike(pattern),
            )
        )

    stmt = stmt.order_by(Project.updated_at.desc(), Project.created_at.desc())
    return list(db.scalars(stmt))


def count_projects_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(Project.status, func.count(Project.id)).group_by(Project.status)).all()
    counts = {"active": 0, "archived": 0}
    for row_status, cnt in rows:
        counts[row_status] = int(cnt)
    return counts


def get_project_or_404(db: Session, project_id: str, *, owner_id: str | None = None) -> Project:
    stmt = select(Project).where(Project.id == project_id)
    if owner_id is not None:
        stmt = stmt.where(Project.owner_id == owner_id)
    project = db.scalar(stmt)
    if project is None:
        raise AppError("project_not_found", f"Project '{project_id}' was not found.", 404)
    return project


def create_project(
    db: Session,
    payload: ProjectCreate,
    *,
    owner_id: str | None = None,
) -> Project:
    now = utc_now()
    project = Project(
        name=payload.name,
        description=payload.description,
        research_objective=payload.research_objective,
        research_questions=payload.research_questions,
        status="active",
        owner_id=owner_id,
        created_at=now,
        updated_at=now,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def update_project(
    db: Session,
    project_id: str,
    payload: ProjectUpdate,
    *,
    owner_id: str | None = None,
) -> Project:
    project = get_project_or_404(db, project_id, owner_id=owner_id)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return project
    for field, value in updates.items():
        setattr(project, field, value)
    project.updated_at = utc_now()
    db.commit()
    db.refresh(project)
    return project


def delete_project(
    db: Session,
    project_id: str,
    *,
    settings: Settings | None = None,
    owner_id: str | None = None,
) -> None:
    project = get_project_or_404(db, project_id, owner_id=owner_id)
    storage_paths = list(
        db.scalars(select(Document.storage_path).where(Document.project_id == project.id))
    )
    remove_project_from_index(db, project.id, commit=False)
    db.delete(project)
    db.commit()
    if settings is not None:
        for storage_path in storage_paths:
            delete_document_file(settings, storage_path)
