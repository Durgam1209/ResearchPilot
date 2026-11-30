from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.search import ProjectSearchResponse, RebuildIndexResponse, SearchMode
from app.services.indexing import rebuild_project_embeddings, rebuild_project_index
from app.services.projects import get_project_or_404
from app.services.search import search_project_literature

router = APIRouter(tags=["search"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/projects/{project_id}/search", response_model=ProjectSearchResponse)
def search_project_endpoint(
    project_id: str,
    request: Request,
    q: str = Query(default="", max_length=300),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    mode: SearchMode = Query(default="lexical"),
    db: Session = Depends(get_db),
) -> ProjectSearchResponse:
    return search_project_literature(
        db,
        project_id,
        q,
        limit=limit,
        offset=offset,
        mode=mode,
        settings=_get_settings(request),
    )


@router.post("/projects/{project_id}/search/rebuild", response_model=RebuildIndexResponse)
def rebuild_project_search_index_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
) -> RebuildIndexResponse:
    get_project_or_404(db, project_id)
    count = rebuild_project_index(db, project_id)
    return RebuildIndexResponse(project_id=project_id, indexed_chunks=count)


@router.post(
    "/projects/{project_id}/search/rebuild-embeddings",
    response_model=RebuildIndexResponse,
)
def rebuild_project_embeddings_endpoint(
    project_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> RebuildIndexResponse:
    get_project_or_404(db, project_id)
    count = rebuild_project_embeddings(db, _get_settings(request), project_id)
    return RebuildIndexResponse(project_id=project_id, indexed_chunks=count)
