from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.agents import (
    AgentRunCreateRequest,
    AgentRunDetailResponse,
    AgentRunListResponse,
    AgentRunLogResponse,
    LiteratureReviewDraftRequest,
)
from app.schemas.release4 import ManuscriptCreate, ManuscriptDetailResponse, ManuscriptSectionCreate
from app.services import collaboration as collab_service
from app.services import manuscripts as ms_service
from app.services.auth import resolve_acting_user_id
from app.services.agents.orchestrator import (
    ResearchOrchestrator,
    approve_agent_run,
    cancel_agent_run,
    get_agent_run_detail,
    get_agent_run_logs,
    list_agent_runs,
)

router = APIRouter(tags=["multi-agent-orchestrator"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/projects/{project_id}/agents/runs", response_model=AgentRunListResponse)
def list_agent_runs_endpoint(
    project_id: str,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunListResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=False)
    items = list_agent_runs(db, project_id)
    return AgentRunListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/agents/runs",
    response_model=AgentRunDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_agent_workflow_endpoint(
    project_id: str,
    payload: AgentRunCreateRequest,
    request: Request,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunDetailResponse:
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    orchestrator = ResearchOrchestrator(db, _get_settings(request))
    if payload.execute_async:
        return orchestrator.enqueue_workflow(project_id, payload)
    return orchestrator.execute_workflow(project_id, payload)


@router.get("/agent-runs/{run_id}", response_model=AgentRunDetailResponse)
def get_agent_run_endpoint(
    run_id: str,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunDetailResponse:
    detail = get_agent_run_detail(db, run_id)
    collab_service.check_project_permission(db, detail.project_id, x_user_id, require_write=False)
    return detail


@router.get("/agent-runs/{run_id}/logs", response_model=AgentRunLogResponse)
def get_agent_run_logs_endpoint(
    run_id: str,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunLogResponse:
    logs = get_agent_run_logs(db, run_id)
    detail = get_agent_run_detail(db, run_id)
    collab_service.check_project_permission(db, detail.project_id, x_user_id, require_write=False)
    return logs


@router.post("/agent-runs/{run_id}/approve", response_model=AgentRunDetailResponse)
def approve_agent_run_endpoint(
    run_id: str,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunDetailResponse:
    detail = get_agent_run_detail(db, run_id)
    collab_service.check_project_permission(db, detail.project_id, x_user_id, require_write=True)
    return approve_agent_run(db, run_id)


@router.post("/agent-runs/{run_id}/cancel", response_model=AgentRunDetailResponse)
def cancel_agent_run_endpoint(
    run_id: str,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> AgentRunDetailResponse:
    detail = get_agent_run_detail(db, run_id)
    collab_service.check_project_permission(db, detail.project_id, x_user_id, require_write=True)
    return cancel_agent_run(db, run_id)


@router.post(
    "/projects/{project_id}/manuscripts/draft-review",
    status_code=status.HTTP_201_CREATED,
)
def draft_literature_review_endpoint(
    project_id: str,
    payload: LiteratureReviewDraftRequest,
    request: Request,
    x_user_id: str | None = Depends(resolve_acting_user_id),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Workflow E: Orchestrate LiteratureDiscovery + WritingAgent + ReviewerAgent to create an editable draft."""
    collab_service.check_project_permission(db, project_id, x_user_id, require_write=True)
    orchestrator = ResearchOrchestrator(db, _get_settings(request))
    run_detail = orchestrator.execute_workflow(
        project_id,
        AgentRunCreateRequest(
            workflow_type="literature_review_draft",
            request_text=payload.topic,
            document_ids=payload.document_ids,
            provider=payload.provider,
            model=payload.model,
            manuscript_title=payload.title,
        ),
    )

    result_data = run_detail.result or {}
    draft_title = str(result_data.get("title") or payload.title or "Literature Review Draft")
    sections_raw = result_data.get("sections") or []

    manuscript_detail: ManuscriptDetailResponse
    if payload.manuscript_id:
        for sec in sections_raw:
            ms_service.add_section(
                db,
                payload.manuscript_id,
                ManuscriptSectionCreate(
                    section_type=sec.get("section_type", "custom"),
                    title=sec.get("title", "Draft Section"),
                    content=sec.get("content", ""),
                ),
            )
        manuscript_detail = ms_service.get_manuscript_detail(db, payload.manuscript_id)
    else:
        created = ms_service.create_manuscript(
            db,
            project_id,
            ManuscriptCreate(
                title=draft_title[:300],
                target_venue=payload.target_venue,
                include_starter_sections=False,
            ),
        )
        for idx, sec in enumerate(sections_raw):
            created = ms_service.add_section(
                db,
                created.id,
                ManuscriptSectionCreate(
                    section_type=sec.get("section_type", "custom"),
                    title=sec.get("title", f"Section {idx + 1}"),
                    content=sec.get("content", ""),
                    position=idx,
                ),
            )
        manuscript_detail = created

    return {
        "manuscript": manuscript_detail.model_dump(),
        "agent_run": run_detail.model_dump(),
    }
