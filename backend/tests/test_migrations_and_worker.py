from datetime import timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.config import Settings
from app.db.base import utc_now
from app.db.session import build_session_factory
from app.models.job import ProcessingJob
from app.schemas.project import ProjectCreate
from app.services.projects import create_project
from app.workers.queue import enqueue_job, get_queue_stats, recover_stale_jobs
from app.workers.runner import process_single_cycle


def test_alembic_upgrade_and_downgrade(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "migration.db"
    db_url = f"sqlite:///{db_path}"

    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine, _ = build_session_factory(Settings(data_dir=tmp_path, database_url=db_url))
    tables = set(inspect(engine).get_table_names())
    assert {
        "projects",
        "processing_jobs",
        "chunk_embeddings",
        "agent_runs",
        "alembic_version",
    }.issubset(tables)
    engine.dispose()

    command.downgrade(cfg, "base")
    engine, _ = build_session_factory(Settings(data_dir=tmp_path, database_url=db_url))
    tables_after = set(inspect(engine).get_table_names())
    assert "projects" not in tables_after
    assert "processing_jobs" not in tables_after
    assert "chunk_embeddings" not in tables_after
    assert "agent_runs" not in tables_after
    engine.dispose()


def test_worker_queue_claim_and_stale_recovery(test_settings: Settings):
    engine, session_factory = build_session_factory(test_settings)
    try:
        with session_factory() as db:
            project = create_project(db, ProjectCreate(name="Worker Test Project"))
            job = enqueue_job(
                db,
                project_id=project.id,
                job_type="noop_test",
                payload={"sample": True},
            )
            assert job.status == "queued"

        executed: list[str] = []

        def fake_handler(_db, claimed_job: ProcessingJob) -> None:
            executed.append(claimed_job.id)

        ran = process_single_cycle(
            session_factory,
            worker_id="test-worker",
            lease_seconds=60,
            handlers={"noop_test": fake_handler},
        )
        assert ran is True
        assert executed == [job.id]

        with session_factory() as db:
            stats = get_queue_stats(db)
            assert stats["completed"] == 1

            # Simulate stale running job whose lease expired
            stale = ProcessingJob(
                project_id=project.id,
                job_type="noop_test",
                status="running",
                attempts=1,
                max_attempts=3,
                worker_id="crashed-worker",
                lease_expires_at=utc_now() - timedelta(minutes=1),
            )
            db.add(stale)
            db.commit()
            stale_id = stale.id

            recovered = recover_stale_jobs(db)
            assert recovered == 1
            requeued = db.get(ProcessingJob, stale_id)
            assert requeued is not None
            assert requeued.status == "queued"
            assert requeued.worker_id is None
    finally:
        engine.dispose()
