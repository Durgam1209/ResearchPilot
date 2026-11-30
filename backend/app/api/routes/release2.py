from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.project import ProjectResponse
from app.schemas.release2 import (
    ComparisonRequest,
    DiscoverInsightsRequest,
    PaperAnalysisRequest,
    PaperAnalysisResponse,
    PaperComparisonListResponse,
    PaperComparisonResponse,
    ResearchCandidateListResponse,
    ResearchCandidateResponse,
    ResearchCandidateUpdate,
)
from app.services import release2 as r2_service

router = APIRouter(tags=["research-intelligence-r2"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/documents/{document_id}/analysis", response_model=PaperAnalysisResponse | None)
def get_document_analysis_endpoint(
    document_id: str,
    db: Session = Depends(get_db),
) -> PaperAnalysisResponse | None:
    return r2_service.get_document_analysis(db, document_id)


@router.post("/documents/{document_id}/analyze", response_model=PaperAnalysisResponse)
def analyze_document_endpoint(
    document_id: str,
    request: Request,
    payload: PaperAnalysisRequest | None = None,
    db: Session = Depends(get_db),
) -> PaperAnalysisResponse:
    return r2_service.analyze_document(
        db,
        _get_settings(request),
        document_id,
        payload or PaperAnalysisRequest(),
    )


@router.get("/projects/{project_id}/comparisons", response_model=PaperComparisonListResponse)
def list_comparisons_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
) -> PaperComparisonListResponse:
    items = r2_service.list_comparisons(db, project_id)
    return PaperComparisonListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/compare",
    response_model=PaperComparisonResponse,
    status_code=status.HTTP_201_CREATED,
)
def compare_papers_endpoint(
    project_id: str,
    payload: ComparisonRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> PaperComparisonResponse:
    return r2_service.compare_papers(db, _get_settings(request), project_id, payload)


@router.delete("/comparisons/{comparison_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comparison_endpoint(
    comparison_id: str,
    db: Session = Depends(get_db),
) -> Response:
    r2_service.delete_comparison(db, comparison_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/insights", response_model=ResearchCandidateListResponse)
def list_insights_endpoint(
    project_id: str,
    kind: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> ResearchCandidateListResponse:
    items = r2_service.list_candidates(db, project_id, kind=kind, status_filter=status_filter)
    return ResearchCandidateListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/insights/discover",
    response_model=ResearchCandidateListResponse,
    status_code=status.HTTP_201_CREATED,
)
def discover_insights_endpoint(
    project_id: str,
    payload: DiscoverInsightsRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ResearchCandidateListResponse:
    items = r2_service.discover_insights(db, _get_settings(request), project_id, payload)
    return ResearchCandidateListResponse(items=items, total=len(items))


@router.patch("/insights/{candidate_id}", response_model=ResearchCandidateResponse)
def update_insight_endpoint(
    candidate_id: str,
    payload: ResearchCandidateUpdate,
    db: Session = Depends(get_db),
) -> ResearchCandidateResponse:
    return r2_service.update_candidate(db, candidate_id, payload)


@router.delete("/insights/{candidate_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_insight_endpoint(
    candidate_id: str,
    db: Session = Depends(get_db),
) -> Response:
    r2_service.delete_candidate(db, candidate_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/insights/{candidate_id}/promote-question", response_model=ProjectResponse)
def promote_insight_endpoint(
    candidate_id: str,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    return r2_service.promote_candidate_to_question(db, candidate_id)
