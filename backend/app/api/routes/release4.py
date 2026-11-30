from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.models.manuscript_collaboration import ManuscriptFigure, ManuscriptSection
from app.schemas.release4 import (
    BackupListResponse,
    BackupRestoreRequest,
    BackupRestoreResponse,
    BackupSnapshotResponse,
    CitationVerificationResponse,
    ExportFormat,
    ManuscriptCreate,
    ManuscriptDetailResponse,
    ManuscriptFigureCreate,
    ManuscriptListResponse,
    ManuscriptRevisionCreate,
    ManuscriptSectionCreate,
    ManuscriptSectionUpdate,
    ManuscriptUpdate,
    ProjectMemberAdd,
    ProjectMemberListResponse,
    ProjectMemberResponse,
    ProjectMemberUpdate,
    UserCreate,
    UserListResponse,
    UserResponse,
)
from app.services import auth as auth_service
from app.services import backup as backup_service
from app.services import collaboration as collab_service
from app.services import manuscripts as ms_service

router = APIRouter(tags=["manuscript-collaboration-r4"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/users", response_model=UserListResponse)
def list_users_endpoint(db: Session = Depends(get_db)) -> UserListResponse:
    items = collab_service.list_users(db)
    return UserListResponse(items=items, total=len(items))


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user_endpoint(payload: UserCreate, db: Session = Depends(get_db)) -> UserResponse:
    return collab_service.create_user(db, payload)


@router.get("/projects/{project_id}/members", response_model=ProjectMemberListResponse)
def list_project_members_endpoint(
    project_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ProjectMemberListResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=False)
    items = collab_service.list_project_members(db, project_id)
    return ProjectMemberListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_project_member_endpoint(
    project_id: str,
    payload: ProjectMemberAdd,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ProjectMemberResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    return collab_service.add_project_member(db, project_id, payload)


@router.patch("/projects/{project_id}/members/{user_id}", response_model=ProjectMemberResponse)
def update_project_member_endpoint(
    project_id: str,
    user_id: str,
    payload: ProjectMemberUpdate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ProjectMemberResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    return collab_service.update_project_member(db, project_id, user_id, payload)


@router.delete("/projects/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_member_endpoint(
    project_id: str,
    user_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> Response:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    collab_service.remove_project_member(db, project_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/manuscripts", response_model=ManuscriptListResponse)
def list_manuscripts_endpoint(
    project_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptListResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=False)
    items = ms_service.list_manuscripts(db, project_id)
    return ManuscriptListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/manuscripts",
    response_model=ManuscriptDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manuscript_endpoint(
    project_id: str,
    payload: ManuscriptCreate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    return ms_service.create_manuscript(db, project_id, payload)


@router.get("/manuscripts/{manuscript_id}", response_model=ManuscriptDetailResponse)
def get_manuscript_endpoint(
    manuscript_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=False)
    return ms_service.get_manuscript_detail(db, manuscript_id)


@router.patch("/manuscripts/{manuscript_id}", response_model=ManuscriptDetailResponse)
def update_manuscript_endpoint(
    manuscript_id: str,
    payload: ManuscriptUpdate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.update_manuscript(db, manuscript_id, payload)


@router.delete("/manuscripts/{manuscript_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_manuscript_endpoint(
    manuscript_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> Response:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    ms_service.delete_manuscript(db, manuscript_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/manuscripts/{manuscript_id}/sections",
    response_model=ManuscriptDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_section_endpoint(
    manuscript_id: str,
    payload: ManuscriptSectionCreate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.add_section(db, manuscript_id, payload)


@router.patch("/manuscript-sections/{section_id}", response_model=ManuscriptDetailResponse)
def update_section_endpoint(
    section_id: str,
    payload: ManuscriptSectionUpdate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    sec = db.get(ManuscriptSection, section_id)
    if sec is None:
        raise AppError("section_not_found", f"Section '{section_id}' was not found.", 404)
    ms = ms_service.get_manuscript_or_404(db, sec.manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.update_section(db, section_id, payload)


@router.delete("/manuscript-sections/{section_id}", response_model=ManuscriptDetailResponse)
def delete_section_endpoint(
    section_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    sec = db.get(ManuscriptSection, section_id)
    if sec is None:
        raise AppError("section_not_found", f"Section '{section_id}' was not found.", 404)
    ms = ms_service.get_manuscript_or_404(db, sec.manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.delete_section(db, section_id)


@router.post(
    "/manuscripts/{manuscript_id}/figures",
    response_model=ManuscriptDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_figure_endpoint(
    manuscript_id: str,
    payload: ManuscriptFigureCreate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.add_figure(db, manuscript_id, payload)


@router.delete("/manuscript-figures/{figure_id}", response_model=ManuscriptDetailResponse)
def delete_figure_endpoint(
    figure_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    fig = db.get(ManuscriptFigure, figure_id)
    if fig is None:
        raise AppError("figure_not_found", f"Figure/table '{figure_id}' was not found.", 404)
    ms = ms_service.get_manuscript_or_404(db, fig.manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.delete_figure(db, figure_id)


@router.post(
    "/manuscripts/{manuscript_id}/revisions",
    response_model=ManuscriptDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_revision_endpoint(
    manuscript_id: str,
    payload: ManuscriptRevisionCreate,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.create_revision(db, manuscript_id, payload)


@router.post(
    "/manuscripts/{manuscript_id}/revisions/{revision_id}/restore",
    response_model=ManuscriptDetailResponse,
)
def restore_revision_endpoint(
    manuscript_id: str,
    revision_id: str,
    x_user_id: str | None = Depends(auth_service.resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> ManuscriptDetailResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    collab_service.check_project_permission(db, ms.project_id, x_user_id, require_write=True)
    return ms_service.restore_revision(db, manuscript_id, revision_id)


@router.get("/manuscripts/{manuscript_id}/citations", response_model=CitationVerificationResponse)
def verify_citations_endpoint(
    manuscript_id: str, db: Session = Depends(get_db)
) -> CitationVerificationResponse:
    ms = ms_service.get_manuscript_or_404(db, manuscript_id)
    return ms_service.verify_manuscript_citations(db, ms)


@router.get("/manuscripts/{manuscript_id}/export")
def export_manuscript_endpoint(
    manuscript_id: str,
    format: ExportFormat = Query(default="markdown"),
    db: Session = Depends(get_db),
) -> Response:
    filename, media_type, content = ms_service.export_manuscript(db, manuscript_id, format)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/system/backups", response_model=BackupListResponse)
def list_backups_endpoint(request: Request) -> BackupListResponse:
    items = backup_service.list_backups(_get_settings(request))
    return BackupListResponse(items=items, total=len(items))


@router.post(
    "/system/backups",
    response_model=BackupSnapshotResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_backup_endpoint(request: Request) -> BackupSnapshotResponse:
    return backup_service.create_backup_snapshot(_get_settings(request))


@router.get("/system/backups/{filename}/download")
def download_backup_endpoint(filename: str, request: Request) -> FileResponse:
    path = backup_service.resolve_backup_file(_get_settings(request), filename)
    return FileResponse(path=path, media_type="application/zip", filename=path.name)


@router.post("/system/backups/{filename}/restore", response_model=BackupRestoreResponse)
def restore_backup_endpoint(
    filename: str, payload: BackupRestoreRequest, request: Request
) -> BackupRestoreResponse:
    if not payload.confirm:
        raise AppError(
            "restore_confirmation_required",
            "Set confirm=true to restore a backup snapshot.",
            400,
        )
    engine = getattr(request.app.state, "engine", None)
    if engine is not None:
        engine.dispose()
    return backup_service.restore_backup_snapshot(_get_settings(request), filename)
