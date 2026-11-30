"""SQLite-backed persistent job queue foundation.

Planned job types (added in Milestone 2):
- `extract_pdf`: extract page-level text, metadata, chunks, and FTS5 index entries.
- `rebuild_index`: rebuild derived search index entries from persisted chunks.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.models.job import ProcessingJob

JobHandler = Callable[[Session, ProcessingJob], None]


def enqueue_job(
    db: Session,
    *,
    project_id: str,
    job_type: str,
    document_id: str | None = None,
    payload: dict[str, Any] | None = None,
    max_attempts: int = 3,
    commit: bool = True,
) -> ProcessingJob:
    now = utc_now()
    job = ProcessingJob(
        project_id=project_id,
        document_id=document_id,
        job_type=job_type,
        status="queued",
        attempts=0,
        max_attempts=max_attempts,
        progress=0,
        payload_json=payload,
        created_at=now,
        updated_at=now,
    )
    db.add(job)
    if commit:
        db.commit()
        db.refresh(job)
    else:
        db.flush()
    return job


def recover_stale_jobs(db: Session) -> int:
    """Re-queue or fail jobs whose worker lease expired after a crash or restart."""
    from app.models.agents import AgentEvent, AgentRun, AgentTask

    now = utc_now()
    stale_jobs = list(
        db.scalars(
            select(ProcessingJob).where(
                ProcessingJob.status == "running",
                ProcessingJob.lease_expires_at.is_not(None),
                ProcessingJob.lease_expires_at < now,
            )
        )
    )
    recovered = 0
    for job in stale_jobs:
        if job.attempts >= job.max_attempts:
            msg = "Worker lease expired and max retry attempts reached."
            job.status = "failed"
            job.error_message = msg
            job.finished_at = now
            if job.job_type == "agent_workflow" and isinstance(job.payload_json, dict):
                run_id = job.payload_json.get("run_id")
                if run_id:
                    run = db.get(AgentRun, str(run_id))
                    if run is not None and run.status in ("queued", "running"):
                        run.status = "failed"
                        run.validation_status = "failed"
                        run.error_message = msg
                        run.finished_at = now
                        run.updated_at = now
                        for task in db.scalars(select(AgentTask).where(AgentTask.run_id == run.id)):
                            if task.status in ("pending", "running"):
                                task.status = "failed"
                                task.error_message = msg
                                task.finished_at = now
                                task.updated_at = now
                        db.add(
                            AgentEvent(
                                run_id=run.id,
                                event_type="run_failed",
                                summary=f"Workflow failed: {msg}",
                                payload_json={"reason": "lease_expired"},
                                created_at=now,
                            )
                        )
        else:
            job.status = "queued"
            job.worker_id = None
            job.lease_expires_at = None
            job.error_message = "Recovered after interrupted worker execution."
        job.updated_at = now
        recovered += 1
    if recovered:
        db.commit()
    return recovered


def renew_job_lease(db: Session, job_id: str, *, lease_seconds: int = 300) -> bool:
    """Extend a running job's lease timestamp (heartbeat) so active long jobs don't look stale."""
    now = utc_now()
    result = db.execute(
        update(ProcessingJob)
        .where(ProcessingJob.id == job_id, ProcessingJob.status == "running")
        .values(
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            updated_at=now,
        )
    )
    if result.rowcount == 1:
        db.commit()
        return True
    db.rollback()
    return False


def claim_next_job(db: Session, *, worker_id: str, lease_seconds: int = 300) -> ProcessingJob | None:
    """Atomically claim the oldest queued job if attempts remain."""
    now = utc_now()
    lease_expires_at = now + timedelta(seconds=lease_seconds)

    candidate_id = db.scalar(
        select(ProcessingJob.id)
        .where(
            ProcessingJob.status == "queued",
            ProcessingJob.attempts < ProcessingJob.max_attempts,
        )
        .order_by(ProcessingJob.created_at.asc())
        .limit(1)
    )
    if candidate_id is None:
        return None

    result = db.execute(
        update(ProcessingJob)
        .where(
            ProcessingJob.id == candidate_id,
            ProcessingJob.status == "queued",
            ProcessingJob.attempts < ProcessingJob.max_attempts,
        )
        .values(
            status="running",
            worker_id=worker_id,
            attempts=ProcessingJob.attempts + 1,
            started_at=now,
            lease_expires_at=lease_expires_at,
            updated_at=now,
        )
    )
    db.commit()
    if result.rowcount != 1:
        return None
    return db.get(ProcessingJob, candidate_id)


def mark_job_completed(db: Session, job: ProcessingJob) -> ProcessingJob:
    now = utc_now()
    job.status = "completed"
    job.progress = 100
    job.error_message = None
    job.lease_expires_at = None
    job.finished_at = now
    job.updated_at = now
    db.commit()
    db.refresh(job)
    return job


def mark_job_failed(db: Session, job: ProcessingJob, error_message: str) -> ProcessingJob:
    now = utc_now()
    job.status = "failed"
    job.error_message = error_message[:2000]
    job.lease_expires_at = None
    job.finished_at = now
    job.updated_at = now
    db.commit()
    db.refresh(job)
    return job


def get_queue_stats(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(ProcessingJob.status, func.count(ProcessingJob.id)).group_by(ProcessingJob.status)
    ).all()
    stats = {"queued": 0, "running": 0, "completed": 0, "failed": 0}
    for job_status, count in rows:
        if job_status in stats:
            stats[job_status] = int(count)
    return stats
