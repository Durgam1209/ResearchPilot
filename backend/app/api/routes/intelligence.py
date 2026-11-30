import json
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.intelligence import (
    AskQuestionRequest,
    AskQuestionResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationListResponse,
    PaperSummaryRequest,
    PaperSummaryResponse,
    ProviderHealthResponse,
    ProvidersStatusResponse,
)
from app.services import intelligence as intelligence_service
from app.services.ai.factory import list_provider_statuses

router = APIRouter(tags=["intelligence"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/ai/providers", response_model=ProvidersStatusResponse)
def list_ai_providers_endpoint(request: Request) -> ProvidersStatusResponse:
    settings = _get_settings(request)
    statuses = list_provider_statuses(settings)
    return ProvidersStatusResponse(
        active_provider=settings.ai_provider,
        providers=[
            ProviderHealthResponse(
                provider=item.provider,
                status=item.status,
                detail=item.detail,
                default_model=item.default_model,
                available_models=item.available_models or [],
            )
            for item in statuses
        ],
    )


@router.get("/projects/{project_id}/conversations", response_model=ConversationListResponse)
def list_conversations_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    items = intelligence_service.list_conversations(db, project_id)
    return ConversationListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/conversations",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_endpoint(
    project_id: str,
    payload: ConversationCreate,
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    return intelligence_service.create_conversation(db, project_id, payload)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation_endpoint(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    return intelligence_service.get_conversation_detail(db, conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation_endpoint(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> Response:
    intelligence_service.delete_conversation(db, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/messages", response_model=AskQuestionResponse)
def ask_in_conversation_endpoint(
    conversation_id: str,
    payload: AskQuestionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AskQuestionResponse:
    settings = _get_settings(request)
    return intelligence_service.ask_in_conversation(db, settings, conversation_id, payload)


@router.post("/conversations/{conversation_id}/messages/stream")
def ask_in_conversation_stream_endpoint(
    conversation_id: str,
    payload: AskQuestionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream stage events and final grounded Q&A payload as NDJSON chunks."""
    settings = _get_settings(request)

    def _event_iter():
        yield json.dumps({"event": "stage", "stage": "retrieving_and_analyzing"}) + "\n"
        try:
            res = intelligence_service.ask_in_conversation(db, settings, conversation_id, payload)
            yield json.dumps({"event": "done", "data": res.model_dump(mode="json")}) + "\n"
        except Exception as exc:
            yield json.dumps({"event": "error", "message": str(exc)}) + "\n"

    return StreamingResponse(_event_iter(), media_type="application/x-ndjson")


@router.post("/documents/{document_id}/summarize", response_model=PaperSummaryResponse)
def summarize_document_endpoint(
    document_id: str,
    request: Request,
    payload: PaperSummaryRequest | None = None,
    db: Session = Depends(get_db),
) -> PaperSummaryResponse:
    settings = _get_settings(request)
    return intelligence_service.summarize_document(
        db, settings, document_id, payload or PaperSummaryRequest()
    )
