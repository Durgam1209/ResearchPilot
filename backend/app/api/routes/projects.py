from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.project import (
    ProjectCreate,
    ProjectListResponse,
    ProjectResponse,
    ProjectUpdate,
)
from app.services import projects as project_service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=ProjectListResponse)
def list_projects_endpoint(
    status_filter: str = Query(default="active", alias="status"),
    search: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
) -> ProjectListResponse:
    items = project_service.list_projects(db, status_filter=status_filter, search=search)
    return ProjectListResponse(
        items=[ProjectResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project_endpoint(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = project_service.create_project(db, payload)
    return ProjectResponse.model_validate(project)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = project_service.get_project_or_404(db, project_id)
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project_endpoint(
    project_id: str,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = project_service.update_project(db, project_id, payload)
    return ProjectResponse.model_validate(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project_endpoint(
    project_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    settings = getattr(request.app.state, "settings", None) or get_settings()
    project_service.delete_project(db, project_id, settings=settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
