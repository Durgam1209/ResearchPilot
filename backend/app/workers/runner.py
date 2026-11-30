"""Standalone background worker process for ResearchPilot.

Run with:
    python -m app.workers.runner
"""

import argparse
import logging
import signal
import socket
import threading
import time
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import build_session_factory
from app.models.job import ProcessingJob
from app.services.agents.orchestrator import agent_workflow_job, recover_orphaned_agent_runs
from app.services.extraction import extract_document_job, ocr_document_job
from app.services.indexing import rebuild_index_job
from app.workers.queue import (
    JobHandler,
    claim_next_job,
    mark_job_completed,
    mark_job_failed,
    recover_stale_jobs,
    renew_job_lease,
)

logger = logging.getLogger("researchpilot.worker")


def build_default_handlers(settings: Settings) -> dict[str, JobHandler]:
    return {
        "extract_pdf": lambda db, job: extract_document_job(db, job, settings),
        "ocr_pdf": lambda db, job: ocr_document_job(db, job, settings),
        "rebuild_index": rebuild_index_job,
        "agent_workflow": lambda db, job: agent_workflow_job(db, job, settings),
    }


def process_single_cycle(
    session_factory: sessionmaker[Session],
    *,
    worker_id: str,
    lease_seconds: int,
    handlers: dict[str, JobHandler],
) -> bool:
    """Recover stale jobs and process at most one queued job. Returns True if a job ran."""
    with session_factory() as db:
        recovered = recover_stale_jobs(db)
        orphaned = recover_orphaned_agent_runs(db, lease_seconds=lease_seconds)
        if recovered or orphaned:
            logger.info("Recovered %d stale job(s), %d orphaned agent run(s)", recovered, orphaned)

        job: ProcessingJob | None = claim_next_job(
            db, worker_id=worker_id, lease_seconds=lease_seconds
        )
        if job is None:
            return False

        job_id = str(job.id)
        job_type = str(job.job_type)
        handler = handlers.get(job_type)
        if handler is None:
            msg = f"No handler registered for job type '{job_type}'."
            logger.warning("Job %s failed: %s", job_id, msg)
            mark_job_failed(db, job, msg)
            return True

        heartbeat_stop = threading.Event()
        heartbeat_interval = max(10.0, min(60.0, lease_seconds / 4.0))

        def _heartbeat_loop() -> None:
            while not heartbeat_stop.wait(heartbeat_interval):
                try:
                    with session_factory() as hb_db:
                        renew_job_lease(hb_db, job_id, lease_seconds=lease_seconds)
                except Exception:
                    pass

        hb_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
        hb_thread.start()
        try:
            handler(db, job)
            refreshed = db.get(ProcessingJob, job_id)
            if refreshed is not None:
                mark_job_completed(db, refreshed)
                logger.info("Completed job %s (%s)", job_id, job_type)
            else:
                logger.info("Job %s (%s) row removed concurrently; skipping completion mark.", job_id, job_type)
        except Exception as exc:
            db.rollback()
            refreshed = db.get(ProcessingJob, job_id)
            if refreshed is not None:
                mark_job_failed(db, refreshed, f"{type(exc).__name__}: {exc}")
            logger.exception("Job %s (%s) failed", job_id, job_type)
        finally:
            heartbeat_stop.set()
            hb_thread.join(timeout=1.0)
        return True


def run_worker(*, poll_seconds: float, once: bool = False) -> None:
    settings = get_settings()
    settings.ensure_data_directories()
    _, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    worker_id = f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"

    stop_requested = False

    def handle_signal(signum: int, _frame: object) -> None:
        nonlocal stop_requested
        logger.info("Received signal %d; shutting down worker cleanly.", signum)
        stop_requested = True

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    logger.info(
        "ResearchPilot worker %s started (poll=%.1fs, db=%s)",
        worker_id,
        poll_seconds,
        settings.resolved_database_url,
    )

    while not stop_requested:
        ran_job = process_single_cycle(
            session_factory,
            worker_id=worker_id,
            lease_seconds=settings.worker_lease_seconds,
            handlers=handlers,
        )
        if once:
            break
        if not ran_job:
            time.sleep(poll_seconds)

    logger.info("ResearchPilot worker %s stopped.", worker_id)


def main() -> None:
    configure_logging()
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Run the ResearchPilot background worker.")
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=settings.worker_poll_seconds,
        help="Polling interval in seconds when the queue is idle.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single poll/recovery cycle and exit.",
    )
    args = parser.parse_args()
    run_worker(poll_seconds=args.poll_seconds, once=args.once)


if __name__ == "__main__":
    main()
