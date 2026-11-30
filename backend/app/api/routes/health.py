from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.base import utc_now
from app.db.session import get_db
from app.schemas.system import (
    HealthResponse,
    InferenceTelemetryResponse,
    QueueStats,
    SystemStatusResponse,
)
from app.services.ai.factory import get_ai_provider
from app.services.ai.telemetry import (
    get_inference_telemetry_summary,
    probe_ollama_active_runners,
)
from app.services.ocr import is_ocr_available
from app.workers.queue import get_queue_stats

router = APIRouter(tags=["system"])


def _get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/health", response_model=HealthResponse)
def health_check(
    request: Request,
    db: Session = Depends(get_db),
) -> HealthResponse:
    settings = _get_app_settings(request)
    db_status = "connected"
    overall = "ok"
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_status = "error"
        overall = "degraded"

    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database=db_status,
        timestamp=utc_now(),
    )


@router.get("/system/status", response_model=SystemStatusResponse)
def system_status(
    request: Request,
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    settings = _get_app_settings(request)
    db_status = "connected"
    queue_stats = QueueStats(queued=0, running=0, completed=0, failed=0)
    try:
        db.execute(text("SELECT 1"))
        stats = get_queue_stats(db)
        queue_stats = QueueStats(**stats)
    except SQLAlchemyError:
        db_status = "error"

    provider_health = get_ai_provider(settings).health_check()
    ai_status_label = f"{provider_health.provider}: {provider_health.status} (optional for core library & reader)"
    ocr_ok, ocr_engine = is_ocr_available(settings)
    ocr_label = f"{ocr_engine} OCR fallback" if ocr_ok else f"OCR {ocr_engine}"

    return SystemStatusResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        data_dir=str(settings.resolved_data_dir),
        database_status=db_status,
        worker_queue=queue_stats,
        ai_provider_status=ai_status_label,
        pdf_pipeline_status=f"active (PyMuPDF background extraction + {ocr_label})",
        timestamp=utc_now(),
    )


@router.get("/system/inference-telemetry", response_model=InferenceTelemetryResponse)
def inference_telemetry(request: Request) -> InferenceTelemetryResponse:
    settings = _get_app_settings(request)
    summary = get_inference_telemetry_summary()
    runners = probe_ollama_active_runners(settings.ollama_url)
    return InferenceTelemetryResponse(
        ollama_url=settings.ollama_url,
        ollama_model=settings.ollama_model,
        ollama_embed_model=settings.ollama_embed_model,
        ollama_num_ctx=settings.ollama_num_ctx,
        ollama_num_predict=settings.ollama_num_predict,
        ollama_keep_alive=settings.ollama_keep_alive,
        ai_timeout_seconds=settings.ai_timeout_seconds,
        active_runners=runners,
        **summary,
    )
