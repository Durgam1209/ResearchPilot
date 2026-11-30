from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.models.document import Document
from app.models.job import ProcessingJob
from app.models.project import Project
from app.schemas.document import (
    AttentionJobListResponse,
    AttentionJobResponse,
    ProcessingJobResponse,
)
from app.services.documents import retry_extraction_job

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=AttentionJobListResponse)
def list_jobs_endpoint(
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> AttentionJobListResponse:
    stmt = (
        select(ProcessingJob, Project.name, Document.title, Document.original_filename)
        .join(Project, Project.id == ProcessingJob.project_id)
        .outerjoin(Document, Document.id == ProcessingJob.document_id)
    )
    if status == "attention":
        stmt = stmt.where(ProcessingJob.status.in_(["failed", "queued", "running"]))
    elif status in {"queued", "running", "completed", "failed"}:
        stmt = stmt.where(ProcessingJob.status == status)
    elif status is not None:
        raise AppError("invalid_filter", "status must be attention, queued, running, completed, or failed", 400)

    rows = db.execute(
        stmt.order_by(ProcessingJob.updated_at.desc()).limit(limit)
    ).all()

    items = [
        AttentionJobResponse(
            id=job.id,
            project_id=job.project_id,
            project_name=project_name,
            document_id=job.document_id,
            document_title=doc_title or orig_name,
            job_type=job.job_type,
            status=job.status,  # type: ignore[arg-type]
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            error_message=job.error_message,
            updated_at=job.updated_at,
        )
        for job, project_name, doc_title, orig_name in rows
    ]
    return AttentionJobListResponse(items=items, total=len(items))


@router.get("/{job_id}", response_model=ProcessingJobResponse)
def get_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise AppError("job_not_found", f"Processing job '{job_id}' was not found.", 404)
    return ProcessingJobResponse.model_validate(job)


@router.post("/{job_id}/retry", response_model=ProcessingJobResponse)
def retry_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    job = retry_extraction_job(db, job_id)
    return ProcessingJobResponse.model_validate(job)
