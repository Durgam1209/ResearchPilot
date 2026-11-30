from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.agents import AgentEvent, AgentRun, AgentTask
from app.models.job import ProcessingJob
from app.models.research_intelligence import (
    PaperAnalysis,
    PaperComparison,
    ResearchCandidate,
)
from app.schemas.agents import (
    AgentEventResponse,
    AgentPlanStep,
    AgentRunCreateRequest,
    AgentRunDetailResponse,
    AgentRunLogResponse,
    AgentRunResponse,
    AgentTaskResponse,
    WorkflowType,
)
from app.services.agents.comparison import ComparisonAgent
from app.services.agents.contracts import (
    AgentEvidenceItem,
    AnalysisAdvisorOutput,
    ComparisonOutput,
    DatasetAdvisorOutput,
    DiscoveryOutput,
    ExperimentAdvisorOutput,
    PaperAnalystOutput,
    ResearchGapOutput,
    ReviewerOutput,
    WritingOutput,
)
from app.services.agents.analysis_agent import AnalysisAgent
from app.services.agents.dataset_agent import DatasetAgent
from app.services.agents.discovery import LiteratureDiscoveryAgent
from app.services.agents.experiment_agent import ExperimentAgent
from app.services.agents.paper_analyst import PaperAnalystAgent
from app.services.agents.research_gap import ResearchGapAgent
from app.services.agents.reviewer import ReviewerAgent
from app.services.agents.tools import (
    ProjectAgentToolkit,
    format_evidence_prompt,
    format_grouped_evidence_prompt,
    resolve_cited_evidence,
)
from app.services.agents.writing import WritingAgent
from app.services.ai.base import AIProvider, AIProviderError
from app.services.ai.factory import get_ai_provider
from app.services.projects import get_project_or_404
from app.services.release2 import ANALYSIS_PROMPT_VERSION, COMPARISON_DIMENSIONS
from app.workers.queue import enqueue_job

SYNTHESIS_SYSTEM_PROMPT = (
    "You are ResearchPilot's Synthesis Coordinator. "
    "Synthesize the findings from independent Paper Analyst reports ONLY using the separated per-paper evidence passages. "
    "Rules: (1) Keep every factual claim strictly bound to the paper whose passages establish it — never infer a paper's method from another paper's passages. "
    "(2) Distinguish each paper's proposed method from related work or baselines it cites (e.g. original TTT rotation estimation vs Tent entropy minimization vs ITTA learnable consistency). "
    "(3) Surface cross-paper conflicts explicitly; if evidence for a paper is missing, state 'Not established by the retrieved evidence.' "
    "(4) Cite ONLY P1..Pk handles matching the passages supporting each claim. "
    'Respond strictly as JSON: {"answer": string, "direct_evidence": [string], "interpretation": string_or_null, "limitations": string_or_null, "cited_ids": ["P1"]}.'
)


class WorkflowCancelledError(RuntimeError):
    """Raised when an active agent run is cancelled mid-execution."""


def _build_plan(workflow_type: WorkflowType) -> list[dict[str, Any]]:
    if workflow_type == "single_paper_qa":
        steps = [
            AgentPlanStep(step=1, agent="paper_analyst", title="Retrieve & analyze target paper"),
            AgentPlanStep(step=2, agent="reviewer", title="Validate evidence & citations", depends_on=[1]),
        ]
    elif workflow_type == "multi_paper_synthesis":
        steps = [
            AgentPlanStep(step=1, agent="literature_discovery", title="Discover relevant project papers"),
            AgentPlanStep(step=2, agent="paper_analyst", title="Run independent paper analyses", depends_on=[1]),
            AgentPlanStep(step=3, agent="reviewer", title="Synthesize & validate cross-paper claims", depends_on=[2]),
        ]
    elif workflow_type == "paper_comparison":
        steps = [
            AgentPlanStep(step=1, agent="paper_analyst", title="Analyze each selected paper"),
            AgentPlanStep(step=2, agent="comparison", title="Compare structured findings & conflicts", depends_on=[1]),
            AgentPlanStep(step=3, agent="reviewer", title="Validate matrix citations & contradictions", depends_on=[2]),
        ]
    elif workflow_type == "research_gap_discovery":
        steps = [
            AgentPlanStep(step=1, agent="literature_discovery", title="Discover project literature & passages"),
            AgentPlanStep(step=2, agent="paper_analyst", title="Extract findings & limitations per paper", depends_on=[1]),
            AgentPlanStep(step=3, agent="research_gap", title="Propose gaps, questions & hypotheses", depends_on=[2]),
            AgentPlanStep(step=4, agent="reviewer", title="Audit evidence & overstatements", depends_on=[3]),
        ]
    elif workflow_type == "literature_review_draft":
        steps = [
            AgentPlanStep(step=1, agent="literature_discovery", title="Gather project papers & passages"),
            AgentPlanStep(step=2, agent="writing", title="Draft literature review from approved findings", depends_on=[1]),
            AgentPlanStep(step=3, agent="reviewer", title="Audit draft citations & claim support", depends_on=[2]),
        ]
    else:  # studio_advisory
        steps = [
            AgentPlanStep(step=1, agent="dataset", title="Audit project dataset profiles & readiness"),
            AgentPlanStep(step=2, agent="experiment", title="Review planned vs executed experiments", depends_on=[1]),
            AgentPlanStep(step=3, agent="analysis", title="Run deterministic metrics & statistical summary", depends_on=[2]),
            AgentPlanStep(step=4, agent="reviewer", title="Validate studio provenance & numeric claims", depends_on=[3]),
        ]
    return [s.model_dump() for s in steps]


def _compute_elapsed_ms(
    started_at: datetime | None,
    finished_at: datetime | None,
    *,
    is_active: bool,
) -> float | None:
    if started_at is None:
        return None
    end = finished_at or (utc_now() if is_active else None)
    if end is None:
        return None
    start_naive = started_at.replace(tzinfo=None)
    end_naive = end.replace(tzinfo=None)
    return round(max(0.0, (end_naive - start_naive).total_seconds() * 1000.0), 1)


def _derive_current_stage(run: AgentRun, tasks: list[AgentTask]) -> str:
    if run.status in ("completed", "failed", "cancelled", "waiting_for_approval"):
        return run.status
    running_tasks = [t for t in tasks if t.status == "running"]
    if running_tasks:
        last_t = running_tasks[-1]
        return f"{last_t.agent_name}: {last_t.title}"
    if run.status == "queued":
        return "queued_for_worker"
    return "orchestrating"


def _serialize_task(task: AgentTask) -> AgentTaskResponse:
    return AgentTaskResponse(
        id=task.id,
        run_id=task.run_id,
        project_id=task.project_id,
        agent_name=task.agent_name,  # type: ignore[arg-type]
        title=task.title,
        task_order=task.task_order,
        depends_on=[str(x) for x in (task.depends_on_json or [])],
        target_document_id=task.target_document_id,
        input_data=task.input_json or {},
        output_data=task.output_json,
        evidence=list(task.evidence_json or []),
        status=task.status,  # type: ignore[arg-type]
        attempts=task.attempts,
        max_attempts=task.max_attempts,
        error_message=task.error_message,
        elapsed_ms=_compute_elapsed_ms(
            task.started_at, task.finished_at, is_active=task.status == "running"
        ),
        started_at=task.started_at,
        finished_at=task.finished_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _serialize_event(ev: AgentEvent) -> AgentEventResponse:
    return AgentEventResponse(
        id=ev.id,
        run_id=ev.run_id,
        task_id=ev.task_id,
        event_type=ev.event_type,
        agent_name=ev.agent_name,
        summary=ev.summary,
        payload=ev.payload_json or {},
        created_at=ev.created_at,
    )


def _serialize_run_summary(
    run: AgentRun, tasks: list[AgentTask] | None = None
) -> AgentRunResponse:
    task_list = tasks or []
    completed = sum(1 for t in task_list if t.status == "completed")
    failed = sum(1 for t in task_list if t.status == "failed")
    return AgentRunResponse(
        id=run.id,
        project_id=run.project_id,
        workflow_type=run.workflow_type,  # type: ignore[arg-type]
        request_text=run.request_text,
        scope=run.scope_json or {},
        plan=[AgentPlanStep.model_validate(s) for s in (run.plan_json or [])],
        status=run.status,  # type: ignore[arg-type]
        validation_status=run.validation_status,  # type: ignore[arg-type]
        provider=run.provider,
        model=run.model,
        result=run.result_json,
        error_message=run.error_message,
        task_count=len(task_list),
        completed_tasks=completed,
        failed_tasks=failed,
        current_stage=_derive_current_stage(run, task_list),
        elapsed_ms=_compute_elapsed_ms(
            run.started_at,
            run.finished_at,
            is_active=run.status in ("queued", "running", "waiting_for_approval"),
        ),
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        updated_at=run.updated_at,
    )


def get_agent_run_logs(db: Session, run_id: str) -> AgentRunLogResponse:
    detail = get_agent_run_detail(db, run_id)
    log_lines: list[str] = []
    for ev in detail.events:
        actor = ev.agent_name or "orchestrator"
        log_lines.append(f"[{ev.created_at.isoformat()}] [{ev.event_type}/{actor}] {ev.summary}")
    for t in detail.tasks:
        dur = f" ({t.elapsed_ms}ms)" if t.elapsed_ms is not None else ""
        err = f" ERROR={t.error_message}" if t.error_message else ""
        log_lines.append(
            f"[TASK {t.task_order}] [{t.agent_name}] {t.title} -> {t.status} attempt={t.attempts}/{t.max_attempts}{dur}{err}"
        )
    return AgentRunLogResponse(
        run_id=detail.id,
        workflow_type=detail.workflow_type,
        status=detail.status,
        current_stage=detail.current_stage,
        elapsed_ms=detail.elapsed_ms,
        error_message=detail.error_message,
        log_lines=log_lines,
        events=detail.events,
    )


def recover_orphaned_agent_runs(db: Session, *, lease_seconds: int = 300) -> int:
    """Fail any AgentRun stuck in 'running' whose worker job is absent or stale beyond lease_seconds."""
    now = utc_now()
    cutoff = now.replace(tzinfo=None) - timedelta(seconds=lease_seconds)
    active_job_run_ids: set[str] = set()
    for job in db.scalars(
        select(ProcessingJob).where(
            ProcessingJob.job_type == "agent_workflow",
            ProcessingJob.status.in_(("queued", "running")),
        )
    ):
        if isinstance(job.payload_json, dict) and job.payload_json.get("run_id"):
            active_job_run_ids.add(str(job.payload_json["run_id"]))

    running_runs = list(db.scalars(select(AgentRun).where(AgentRun.status == "running")))
    recovered = 0
    for run in running_runs:
        if run.id in active_job_run_ids:
            continue
        upd = (run.updated_at or run.created_at).replace(tzinfo=None)
        if upd < cutoff:
            msg = "Agent run exceeded lease without heartbeat or active worker job."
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
                    summary=f"Orphaned run recovered as failed: {msg}",
                    payload_json={"reason": "orphaned_running"},
                    created_at=now,
                )
            )
            recovered += 1
    if recovered:
        db.commit()
    return recovered


def list_agent_runs(db: Session, project_id: str) -> list[AgentRunResponse]:
    get_project_or_404(db, project_id)
    runs = list(
        db.scalars(
            select(AgentRun)
            .where(AgentRun.project_id == project_id)
            .order_by(AgentRun.created_at.desc())
        )
    )
    if not runs:
        return []
    tasks = list(
        db.scalars(
            select(AgentTask).where(AgentTask.run_id.in_([r.id for r in runs]))
        )
    )
    by_run: dict[str, list[AgentTask]] = {}
    for t in tasks:
        by_run.setdefault(t.run_id, []).append(t)
    return [_serialize_run_summary(r, by_run.get(r.id, [])) for r in runs]


def get_agent_run_detail(db: Session, run_id: str) -> AgentRunDetailResponse:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise AppError("agent_run_not_found", f"Agent run '{run_id}' was not found.", 404)
    tasks = list(
        db.scalars(
            select(AgentTask)
            .where(AgentTask.run_id == run.id)
            .order_by(AgentTask.task_order.asc(), AgentTask.created_at.asc())
        )
    )
    events = list(
        db.scalars(
            select(AgentEvent)
            .where(AgentEvent.run_id == run.id)
            .order_by(AgentEvent.created_at.asc(), AgentEvent.id.asc())
        )
    )
    summary = _serialize_run_summary(run, tasks)
    return AgentRunDetailResponse(
        **summary.model_dump(),
        tasks=[_serialize_task(t) for t in tasks],
        events=[_serialize_event(e) for e in events],
    )


def cancel_agent_run(db: Session, run_id: str) -> AgentRunDetailResponse:
    run = db.get(AgentRun, run_id)
    if run is None:
        raise AppError("agent_run_not_found", f"Agent run '{run_id}' was not found.", 404)
    if run.status in ("completed", "failed", "cancelled"):
        return get_agent_run_detail(db, run.id)

    now = utc_now()
    run.status = "cancelled"
    run.finished_at = now
    run.updated_at = now
    for task in db.scalars(select(AgentTask).where(AgentTask.run_id == run.id)):
        if task.status in ("pending", "running"):
            task.status = "cancelled"
            task.finished_at = now
            task.updated_at = now
    db.add(
        AgentEvent(
            run_id=run.id,
            event_type="run_cancelled",
            summary="Agent workflow was cancelled by researcher request.",
            payload_json={},
            created_at=now,
        )
    )
    db.commit()
    return get_agent_run_detail(db, run.id)


def _finalize_staged_writes(db: Session, run: AgentRun, result_payload: dict[str, Any]) -> dict[str, Any]:
    """Persist staged Release 2 comparison or gap candidates idempotently upon completion/approval."""
    finalized = dict(result_payload)
    now = utc_now()

    staged_comp = finalized.pop("_staged_comparison", None)
    if isinstance(staged_comp, dict) and not finalized.get("comparison_id"):
        comp_record = PaperComparison(
            project_id=run.project_id,
            title=str(staged_comp["title"])[:255],
            document_ids_json=staged_comp["document_ids"],
            matrix_json=staged_comp["matrix"],
            created_at=now,
        )
        db.add(comp_record)
        db.flush()
        finalized["comparison_id"] = comp_record.id

    staged_cands = finalized.pop("_staged_candidates", None)
    if isinstance(staged_cands, dict) and not finalized.get("candidate_ids"):
        candidate_ids: list[str] = []
        used_model = str(staged_cands.get("model") or "unknown")
        used_provider = str(staged_cands.get("provider") or run.provider or "ollama")
        for item in staged_cands.get("items") or []:
            rec = ResearchCandidate(
                project_id=run.project_id,
                kind=item["kind"],
                title=str(item["title"])[:300],
                description=item["description"],
                rationale=item.get("rationale"),
                document_ids_json=item.get("document_ids") or [],
                citations_json=item.get("citations") or [],
                status="candidate",
                provider=used_provider,
                model=used_model,
                created_at=now,
                updated_at=now,
            )
            db.add(rec)
            db.flush()
            candidate_ids.append(rec.id)
        finalized["candidate_ids"] = candidate_ids

    return finalized


def approve_agent_run(db: Session, run_id: str) -> AgentRunDetailResponse:
    """Approve a paused agent run (`waiting_for_approval`) and commit staged outputs."""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise AppError("agent_run_not_found", f"Agent run '{run_id}' was not found.", 404)
    if run.status != "waiting_for_approval":
        raise AppError(
            "agent_run_not_awaiting_approval",
            f"Agent run '{run_id}' is '{run.status}', not awaiting approval.",
            409,
        )

    now = utc_now()
    finalized_payload = _finalize_staged_writes(db, run, dict(run.result_json or {}))
    run.result_json = finalized_payload
    run.status = "completed"
    run.finished_at = now
    run.updated_at = now
    db.add(
        AgentEvent(
            run_id=run.id,
            event_type="run_approved",
            summary="Researcher approved staged outputs; results finalized and saved.",
            payload_json={
                "comparison_id": finalized_payload.get("comparison_id"),
                "candidate_count": len(finalized_payload.get("candidate_ids") or []),
            },
            created_at=now,
        )
    )
    db.add(
        AgentEvent(
            run_id=run.id,
            event_type="run_completed",
            summary=f"Workflow '{run.workflow_type}' completed after researcher approval.",
            payload_json={"validation_status": run.validation_status},
            created_at=now,
        )
    )
    db.commit()
    return get_agent_run_detail(db, run.id)


class ResearchOrchestrator:
    """Deterministic multi-agent coordinator managing workflow plans, subtasks, retries, and validation."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.discovery_agent = LiteratureDiscoveryAgent()
        self.analyst_agent = PaperAnalystAgent()
        self.comparison_agent = ComparisonAgent()
        self.gap_agent = ResearchGapAgent()
        self.reviewer_agent = ReviewerAgent()
        self.writing_agent = WritingAgent()
        self.dataset_agent = DatasetAgent()
        self.experiment_agent = ExperimentAgent()
        self.analysis_agent = AnalysisAgent()

    def _emit(
        self,
        run_id: str,
        event_type: str,
        summary: str,
        *,
        task_id: str | None = None,
        agent_name: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            AgentEvent(
                run_id=run_id,
                task_id=task_id,
                event_type=event_type,
                agent_name=agent_name,
                summary=summary,
                payload_json=payload or {},
                created_at=utc_now(),
            )
        )

    def _check_cancelled(self, run: AgentRun) -> None:
        self.db.refresh(run)
        if run.status == "cancelled":
            raise WorkflowCancelledError("Agent run was cancelled.")

    def _create_task(
        self,
        run: AgentRun,
        *,
        agent_name: str,
        title: str,
        order: int,
        depends_on: list[str] | None = None,
        target_document_id: str | None = None,
        input_data: dict[str, Any] | None = None,
        max_attempts: int = 2,
    ) -> AgentTask:
        now = utc_now()
        task = AgentTask(
            run_id=run.id,
            project_id=run.project_id,
            agent_name=agent_name,
            title=title,
            task_order=order,
            depends_on_json=depends_on or [],
            target_document_id=target_document_id,
            input_json=input_data or {},
            evidence_json=[],
            status="pending",
            attempts=0,
            max_attempts=max_attempts,
            created_at=now,
            updated_at=now,
        )
        self.db.add(task)
        self.db.flush()
        return task

    def _run_task_with_retry(self, run: AgentRun, task: AgentTask, fn: Any) -> Any:
        self._check_cancelled(run)
        task.status = "running"
        task.started_at = utc_now()
        self._emit(
            run.id,
            "task_started",
            f"Started {task.agent_name}: {task.title}",
            task_id=task.id,
            agent_name=task.agent_name,
        )
        self.db.commit()

        last_exc: Exception | None = None
        for attempt in range(1, task.max_attempts + 1):
            task.attempts = attempt
            try:
                result = fn()
                return result
            except AIProviderError as exc:
                last_exc = exc
                # Do not multiply-retry timeouts, unavailable Ollama, or JSON failures already retried by provider
                break
            except Exception as exc:
                last_exc = exc
                if attempt < task.max_attempts:
                    self._emit(
                        run.id,
                        "task_retried",
                        f"Retrying {task.agent_name} (attempt {attempt + 1}/{task.max_attempts}): {exc}",
                        task_id=task.id,
                        agent_name=task.agent_name,
                    )
                    self.db.commit()

        task.status = "failed"
        task.error_message = str(last_exc)
        task.finished_at = utc_now()
        self._emit(
            run.id,
            "task_failed",
            f"{task.agent_name} failed after {task.attempts} attempt(s): {last_exc}",
            task_id=task.id,
            agent_name=task.agent_name,
        )
        self.db.commit()
        assert last_exc is not None
        raise last_exc

    def _complete_task(
        self,
        run: AgentRun,
        task: AgentTask,
        output_data: dict[str, Any],
        evidence: list[AgentEvidenceItem],
        summary: str,
    ) -> None:
        task.status = "completed"
        task.output_json = output_data
        task.evidence_json = [e.model_dump() for e in evidence]
        task.finished_at = utc_now()
        task.updated_at = utc_now()
        self._emit(
            run.id,
            "task_completed",
            summary,
            task_id=task.id,
            agent_name=task.agent_name,
            payload={"evidence_count": len(evidence)},
        )
        self.db.commit()

    def _persist_structured_analysis(
        self,
        project_id: str,
        analyst_out: PaperAnalystOutput,
        provider_name: str,
        model_name: str,
    ) -> None:
        existing = self.db.scalar(
            select(PaperAnalysis).where(PaperAnalysis.document_id == analyst_out.document_id)
        )
        now = utc_now()
        if existing is None:
            self.db.add(
                PaperAnalysis(
                    project_id=project_id,
                    document_id=analyst_out.document_id,
                    fields_json=analyst_out.structured_fields,
                    provider=provider_name,
                    model=model_name,
                    prompt_version=ANALYSIS_PROMPT_VERSION,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            existing.fields_json = analyst_out.structured_fields
            existing.provider = provider_name
            existing.model = model_name
            existing.prompt_version = ANALYSIS_PROMPT_VERSION
            existing.updated_at = now
        self.db.commit()

    def _run_parallel_structured_analysts(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        *,
        docs: list[tuple[str, str]],
        provider: AIProvider,
        model_name: str | None,
        refresh: bool,
        start_order: int,
        depends_on: list[str],
    ) -> tuple[list[PaperAnalystOutput], list[AgentTask]]:
        """Execute independent per-paper PaperAnalyst subtasks concurrently with safe DB synchronization."""
        self._check_cancelled(run)
        prepared: list[tuple[AgentTask, str, str, list[AgentEvidenceItem], dict[str, Any] | None]] = []
        for idx, (doc_id, doc_title) in enumerate(docs):
            cached = None if refresh else toolkit.get_cached_paper_analysis(doc_id)
            if cached is not None and cached.prompt_version != ANALYSIS_PROMPT_VERSION:
                cached = None
            cached_fields = (
                toolkit.serialize_analysis_fields(cached) if cached is not None else None
            )
            passages = (
                []
                if cached_fields is not None
                else toolkit.get_document_passages(
                    doc_id, limit=6, structured_analysis=True
                )
            )
            task = self._create_task(
                run,
                agent_name="paper_analyst",
                title=f"Analyze paper: {doc_title}",
                order=start_order + idx,
                depends_on=depends_on,
                target_document_id=doc_id,
                input_data={"document_id": doc_id, "document_title": doc_title, "mode": "structured_extraction"},
            )
            task.status = "running"
            task.started_at = utc_now()
            task.attempts = 1
            self._emit(
                run.id,
                "task_started",
                f"Started paper_analyst for '{doc_title}'",
                task_id=task.id,
                agent_name="paper_analyst",
                payload={"document_id": doc_id, "cached": cached_fields is not None},
            )
            prepared.append((task, doc_id, doc_title, passages, cached_fields))
        self.db.commit()

        outputs_by_doc: dict[str, PaperAnalystOutput] = {}
        tasks_out: list[AgentTask] = [item[0] for item in prepared]
        first_error: Exception | None = None

        def _worker(
            item: tuple[AgentTask, str, str, list[AgentEvidenceItem], dict[str, Any] | None]
        ) -> tuple[AgentTask, PaperAnalystOutput]:
            task, doc_id, doc_title, passages, cached_fields = item
            out = self.analyst_agent.run_structured_analysis(
                document_id=doc_id,
                document_title=doc_title,
                passages=passages,
                provider=provider,
                model=model_name,
                cached_fields=cached_fields,
            )
            return task, out

        workers = 1 if hasattr(provider, "responses") else min(3, max(1, len(prepared)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_worker, item): item[0] for item in prepared}
            for fut in as_completed(futures):
                task_ref = futures[fut]
                try:
                    task_obj, out = fut.result()
                    outputs_by_doc[out.document_id] = out
                    if not out.reused_cached_analysis:
                        used_model = model_name or getattr(provider, "default_model", None) or "unknown"
                        self._persist_structured_analysis(
                            run.project_id, out, provider.provider_name, used_model
                        )
                    self._complete_task(
                        run,
                        task_obj,
                        out.model_dump(),
                        out.evidence,
                        f"Paper Analyst completed '{out.document_title}' ({len(out.evidence)} evidence ref(s)).",
                    )
                except Exception as exc:
                    task_ref.status = "failed"
                    task_ref.error_message = str(exc)
                    task_ref.finished_at = utc_now()
                    self._emit(
                        run.id,
                        "task_failed",
                        f"Paper Analyst failed on '{task_ref.title}': {exc}",
                        task_id=task_ref.id,
                        agent_name="paper_analyst",
                    )
                    self.db.commit()
                    if first_error is None:
                        first_error = exc

        if first_error is not None:
            raise first_error

        ordered_outputs = [outputs_by_doc[doc_id] for doc_id, _ in docs if doc_id in outputs_by_doc]
        return ordered_outputs, tasks_out

    def _create_run_record(
        self,
        project_id: str,
        payload: AgentRunCreateRequest,
        *,
        initial_status: str,
        provider_name: str,
        used_model: str | None,
        extra_scope: dict[str, Any] | None = None,
    ) -> AgentRun:
        now = utc_now()
        scope_dict = {
            "document_ids": list(dict.fromkeys(payload.document_ids)),
            "require_approval": payload.require_approval,
            **(extra_scope or {}),
        }
        run = AgentRun(
            project_id=project_id,
            workflow_type=payload.workflow_type,
            request_text=payload.request_text.strip(),
            scope_json=scope_dict,
            plan_json=_build_plan(payload.workflow_type),
            status=initial_status,
            validation_status="pending",
            provider=provider_name,
            model=used_model,
            created_at=now,
            started_at=now if initial_status == "running" else None,
            updated_at=now,
        )
        self.db.add(run)
        self.db.flush()
        self._emit(
            run.id,
            "plan_created",
            f"Orchestrator created {len(run.plan_json)}-step execution plan for '{payload.workflow_type}'.",
            payload={"workflow_type": payload.workflow_type, "require_approval": payload.require_approval},
        )
        if initial_status == "queued":
            self._emit(
                run.id,
                "run_queued",
                f"Queued '{payload.workflow_type}' for persistent background-worker execution.",
                payload={"workflow_type": payload.workflow_type},
            )
        self.db.commit()
        return run

    def enqueue_workflow(
        self,
        project_id: str,
        payload: AgentRunCreateRequest,
        *,
        extra_scope: dict[str, Any] | None = None,
    ) -> AgentRunDetailResponse:
        """Persist a queued AgentRun and enqueue a worker `agent_workflow` ProcessingJob, deduplicating rapid repeats."""
        get_project_or_404(self.db, project_id)
        norm_req = payload.request_text.strip()
        norm_docs = sorted(dict.fromkeys(payload.document_ids))
        active_dups = list(
            self.db.scalars(
                select(AgentRun).where(
                    AgentRun.project_id == project_id,
                    AgentRun.workflow_type == payload.workflow_type,
                    AgentRun.request_text == norm_req,
                    AgentRun.status.in_(("queued", "running")),
                )
            )
        )
        for cand in active_dups:
            cand_docs = sorted((cand.scope_json or {}).get("document_ids") or [])
            if cand_docs == norm_docs:
                return get_agent_run_detail(self.db, cand.id)

        provider = get_ai_provider(self.settings, payload.provider)
        model_name = (payload.model or "").strip() or None
        used_model = model_name or getattr(provider, "default_model", None)
        run = self._create_run_record(
            project_id,
            payload,
            initial_status="queued",
            provider_name=provider.provider_name,
            used_model=used_model,
            extra_scope=extra_scope,
        )
        enqueue_job(
            self.db,
            project_id=project_id,
            job_type="agent_workflow",
            payload={"run_id": run.id, "request": payload.model_dump()},
            max_attempts=1,
            commit=True,
        )
        return get_agent_run_detail(self.db, run.id)

    def execute_existing_run(
        self,
        run_id: str,
        payload: AgentRunCreateRequest,
        *,
        provider_override: AIProvider | None = None,
        raise_on_failure: bool = False,
    ) -> AgentRunDetailResponse:
        """Execute an existing AgentRun (synchronous launch or background worker claim)."""
        run = self.db.get(AgentRun, run_id)
        if run is None:
            raise AppError("agent_run_not_found", f"Agent run '{run_id}' was not found.", 404)
        if run.status == "cancelled":
            return get_agent_run_detail(self.db, run.id)

        toolkit = ProjectAgentToolkit(self.db, run.project_id, self.settings)
        provider = provider_override or get_ai_provider(self.settings, payload.provider)
        model_name = (payload.model or "").strip() or None

        if run.status != "running":
            now = utc_now()
            run.status = "running"
            run.started_at = run.started_at or now
            run.updated_at = now
            self._emit(
                run.id,
                "run_started",
                f"Orchestrator started executing '{payload.workflow_type}'.",
                payload={"workflow_type": payload.workflow_type},
            )
            self.db.commit()

        try:
            if payload.workflow_type == "single_paper_qa":
                result_payload, validation = self._exec_single_paper_qa(
                    run, toolkit, payload, provider, model_name
                )
            elif payload.workflow_type == "multi_paper_synthesis":
                result_payload, validation = self._exec_multi_paper_synthesis(
                    run, toolkit, payload, provider, model_name
                )
            elif payload.workflow_type == "paper_comparison":
                result_payload, validation = self._exec_paper_comparison(
                    run, toolkit, payload, provider, model_name
                )
            elif payload.workflow_type == "research_gap_discovery":
                result_payload, validation = self._exec_research_gap_discovery(
                    run, toolkit, payload, provider, model_name
                )
            elif payload.workflow_type == "literature_review_draft":
                result_payload, validation = self._exec_literature_review_draft(
                    run, toolkit, payload, provider, model_name
                )
            else:
                result_payload, validation = self._exec_studio_advisory(
                    run, toolkit, payload, provider, model_name
                )

            self._check_cancelled(run)
            if payload.workflow_type in ("single_paper_qa", "multi_paper_synthesis"):
                if not str(result_payload.get("answer") or "").strip():
                    raise RuntimeError(
                        "Workflow produced an empty final answer; refusing to mark run Completed without a persisted response."
                    )
            now = utc_now()
            if payload.require_approval:
                run.status = "waiting_for_approval"
                run.validation_status = validation.validation_status
                run.result_json = result_payload
                run.updated_at = now
                self._emit(
                    run.id,
                    "approval_requested",
                    (
                        f"Reviewer finished audit (validation={validation.validation_status}). "
                        "Awaiting researcher approval before finalizing and saving staged records."
                    ),
                    payload={"validation_status": validation.validation_status},
                )
                self.db.commit()
            else:
                finalized_payload = _finalize_staged_writes(self.db, run, result_payload)
                if not finalized_payload:
                    raise RuntimeError("Finalized workflow result payload is empty.")
                run.result_json = finalized_payload
                self.db.flush()
                run.status = "completed"
                run.validation_status = validation.validation_status
                run.finished_at = now
                run.updated_at = now
                self._emit(
                    run.id,
                    "run_completed",
                    f"Workflow '{payload.workflow_type}' completed (validation={validation.validation_status}).",
                    payload={"validation_status": validation.validation_status},
                )
                self.db.commit()
        except WorkflowCancelledError:
            return get_agent_run_detail(self.db, run.id)
        except Exception as exc:
            try:
                self.db.rollback()
            except Exception:
                pass
            refreshed = self.db.get(AgentRun, run.id)
            if refreshed is not None and refreshed.status == "cancelled":
                return get_agent_run_detail(self.db, refreshed.id)
            err_msg = f"{type(exc).__name__}: {exc}" if not isinstance(exc, AppError) else str(exc)
            fail_now = utc_now()
            target_run = refreshed or run
            target_run.status = "failed"
            target_run.validation_status = "failed"
            target_run.error_message = err_msg
            target_run.finished_at = fail_now
            target_run.updated_at = fail_now
            for task in self.db.scalars(select(AgentTask).where(AgentTask.run_id == target_run.id)):
                if task.status in ("pending", "running"):
                    task.status = "failed"
                    task.error_message = err_msg
                    task.finished_at = fail_now
                    task.updated_at = fail_now
            self._emit(
                target_run.id,
                "run_failed",
                f"Workflow '{payload.workflow_type}' failed: {err_msg}",
            )
            self.db.commit()
            if raise_on_failure or isinstance(exc, AppError):
                raise

        return get_agent_run_detail(self.db, run.id)

    def execute_workflow(
        self,
        project_id: str,
        payload: AgentRunCreateRequest,
        *,
        provider_override: AIProvider | None = None,
        extra_scope: dict[str, Any] | None = None,
        raise_on_failure: bool = False,
    ) -> AgentRunDetailResponse:
        get_project_or_404(self.db, project_id)
        provider = provider_override or get_ai_provider(self.settings, payload.provider)
        model_name = (payload.model or "").strip() or None
        used_model = model_name or getattr(provider, "default_model", None)
        run = self._create_run_record(
            project_id,
            payload,
            initial_status="running",
            provider_name=provider.provider_name,
            used_model=used_model,
            extra_scope=extra_scope,
        )
        return self.execute_existing_run(
            run.id,
            payload,
            provider_override=provider,
            raise_on_failure=raise_on_failure,
        )

    def _exec_single_paper_qa(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        docs = toolkit.list_ready_documents(payload.document_ids or None)
        if not docs:
            raise AppError("no_ready_papers", "Select an extracted ready paper for single-paper Q&A.", 409)
        target_doc = docs[0]
        doc_title = target_doc.title or target_doc.original_filename
        passages = toolkit.get_document_passages(target_doc.id, query=payload.request_text, limit=4)
        self._emit(
            run.id,
            "tool_called",
            f"Toolkit retrieved {len(passages)} scoped passage(s) from '{doc_title}'.",
            payload={"tool": "get_document_passages", "count": len(passages)},
        )

        analyst_task = self._create_task(
            run,
            agent_name="paper_analyst",
            title=f"Analyze '{doc_title}'",
            order=1,
            target_document_id=target_doc.id,
            input_data={"question": payload.request_text, "document_id": target_doc.id},
        )
        analyst_out: PaperAnalystOutput = self._run_task_with_retry(
            run,
            analyst_task,
            lambda: self.analyst_agent.run_qa(
                document_id=target_doc.id,
                document_title=doc_title,
                question=payload.request_text,
                passages=passages,
                provider=provider,
                model=model_name,
            ),
        )
        self._complete_task(
            run,
            analyst_task,
            analyst_out.model_dump(),
            analyst_out.evidence,
            f"Paper Analyst answered using {len(analyst_out.evidence)} verified passage(s).",
        )

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Validate single-paper answer citations",
            order=2,
            depends_on=[analyst_task.id],
            input_data={"document_id": target_doc.id},
        )
        allowed_chunks = {p.chunk_id for p in passages}
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_qa(
                toolkit,
                answer=analyst_out.answer or "",
                claims=analyst_out.direct_evidence,
                evidence=analyst_out.evidence,
                allowed_chunk_ids=allowed_chunks,
            ),
        )
        self._complete_task(
            run,
            rev_task,
            review_out.model_dump(),
            analyst_out.evidence,
            review_out.summary,
        )

        return (
            {
                "answer": analyst_out.answer,
                "direct_evidence": analyst_out.direct_evidence,
                "interpretation": None,
                "limitations": analyst_out.limitations,
                "evidence": [e.model_dump() for e in analyst_out.evidence],
                "reviewer": review_out.model_dump(),
            },
            review_out,
        )

    def _exec_multi_paper_synthesis(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        disc_task = self._create_task(
            run,
            agent_name="literature_discovery",
            title="Discover relevant papers for synthesis",
            order=1,
            input_data={"query": payload.request_text, "document_ids": payload.document_ids},
        )
        discovery_out: DiscoveryOutput = self._run_task_with_retry(
            run,
            disc_task,
            lambda: self.discovery_agent.run(
                toolkit, query=payload.request_text, document_ids=payload.document_ids or None, max_docs=4
            ),
        )
        self._complete_task(
            run,
            disc_task,
            discovery_out.model_dump(),
            discovery_out.passages,
            discovery_out.rationale,
        )

        if not discovery_out.documents:
            review_empty = ReviewerOutput(
                validation_status="needs_review",
                checked_claims=0,
                supported_claims=0,
                summary="Insufficient evidence: no extracted papers matched this project scope.",
            )
            return (
                {
                    "answer": "Insufficient evidence: no matching extracted passages were found in the selected papers.",
                    "direct_evidence": [],
                    "interpretation": None,
                    "limitations": "No ready documents available.",
                    "evidence": [],
                    "reviewer": review_empty.model_dump(),
                },
                review_empty,
            )

        # Launch independent PaperAnalyst subtasks concurrently (1 per discovered paper)
        docs_pairs = [(d.document_id, d.document_title) for d in discovery_out.documents]
        passages_by_doc: dict[str, list[AgentEvidenceItem]] = {}
        for p in discovery_out.passages:
            passages_by_doc.setdefault(p.document_id, []).append(p)
        # Ensure each paper enters PaperAnalyst with its own dedicated scoped passages
        for did, _dtitle in docs_pairs:
            existing = passages_by_doc.get(did, [])
            if len(existing) < 3:
                per_doc = toolkit.get_document_passages(did, query=payload.request_text, limit=4)
                seen_ids = {p.chunk_id for p in existing}
                for item in per_doc:
                    if item.chunk_id not in seen_ids:
                        seen_ids.add(item.chunk_id)
                        existing.append(item)
                passages_by_doc[did] = existing[:4]

        analyst_tasks: list[AgentTask] = []
        for idx, (doc_id, doc_title) in enumerate(docs_pairs):
            t = self._create_task(
                run,
                agent_name="paper_analyst",
                title=f"QA analysis: {doc_title}",
                order=2 + idx,
                depends_on=[disc_task.id],
                target_document_id=doc_id,
                input_data={"document_id": doc_id, "question": payload.request_text},
            )
            t.status = "running"
            t.started_at = utc_now()
            t.attempts = 1
            analyst_tasks.append(t)
        self.db.commit()

        analyst_outputs: dict[str, PaperAnalystOutput] = {}
        first_err: Exception | None = None

        def _qa_worker(pair: tuple[AgentTask, str, str]) -> tuple[AgentTask, PaperAnalystOutput]:
            task_obj, did, dtitle = pair
            isolated_q = (
                f"Using ONLY paper '{dtitle}', answer what THIS paper reports for: {payload.request_text} "
                f"(Do not answer about other papers not in these passages; distinguish proposed method from cited baselines.)"
            )
            return task_obj, self.analyst_agent.run_qa(
                document_id=did,
                document_title=dtitle,
                question=isolated_q,
                passages=passages_by_doc.get(did, []),
                provider=provider,
                model=model_name,
            )

        with ThreadPoolExecutor(max_workers=min(3, len(analyst_tasks))) as pool:
            futs = {
                pool.submit(_qa_worker, (t, d_id, d_title)): t
                for t, (d_id, d_title) in zip(analyst_tasks, docs_pairs, strict=True)
            }
            for fut in as_completed(futs):
                t_ref = futs[fut]
                try:
                    t_done, out = fut.result()
                    analyst_outputs[out.document_id] = out
                    self._complete_task(
                        run,
                        t_done,
                        out.model_dump(),
                        out.evidence,
                        f"Analyzed '{out.document_title}' ({len(out.evidence)} citation(s)).",
                    )
                except Exception as exc:
                    t_ref.status = "failed"
                    t_ref.error_message = str(exc)
                    t_ref.finished_at = utc_now()
                    self._emit(
                        run.id,
                        "task_failed",
                        f"Paper Analyst subtask failed: {exc}",
                        task_id=t_ref.id,
                        agent_name="paper_analyst",
                    )
                    self.db.commit()
                    if first_err is None:
                        first_err = exc

        if first_err is not None:
            raise first_err

        ordered_analysts = [analyst_outputs[did] for did, _ in docs_pairs if did in analyst_outputs]
        merged_ev: list[AgentEvidenceItem] = []
        seen_c: set[str] = set()
        for a in ordered_analysts:
            for ev in a.evidence:
                if ev.chunk_id not in seen_c:
                    seen_c.add(ev.chunk_id)
                    merged_ev.append(ev)
        if not merged_ev:
            merged_ev = discovery_out.passages[:4]

        analyst_summaries = "\n".join(
            f"- Paper '{a.document_title}' (doc={a.document_id[:8]}): {a.answer}"
            for a in ordered_analysts
        )
        synth_prompt, key_map = format_grouped_evidence_prompt(
            f"Question: {payload.request_text}\n\nIndependent Paper Analyst findings (each strictly about its own paper):\n{analyst_summaries}",
            merged_ev[:8],
            max_chars=280,
        )
        synth_raw = provider.generate_structured(
            synth_prompt,
            system_prompt=SYNTHESIS_SYSTEM_PROMPT,
            model=model_name,
        )
        answer_text = str(synth_raw.get("answer") or "").strip() or (
            " ".join(f"{a.document_title}: {a.answer}" for a in ordered_analysts if a.answer).strip()
        )
        raw_ev = synth_raw.get("direct_evidence")
        direct_ev = (
            [str(x).strip() for x in raw_ev if str(x).strip()]
            if isinstance(raw_ev, list)
            else [e for a in ordered_analysts for e in a.direct_evidence][:5]
        )
        interpretation = str(synth_raw.get("interpretation") or "").strip() or None
        limitations = str(synth_raw.get("limitations") or "").strip() or None
        # Only retain explicitly cited passages validated against retrieved handles; never blindly attach uncited passages
        final_citations = resolve_cited_evidence(
            synth_raw.get("cited_ids") or synth_raw.get("citations"), key_map
        )
        if not final_citations and merged_ev:
            # Keep only analyst-verified citations that actually came from independent paper analysts
            analyst_verified = [ev for a in ordered_analysts for ev in a.evidence]
            seen_verified: set[str] = set()
            final_citations = []
            for ev in analyst_verified:
                if ev.chunk_id not in seen_verified:
                    seen_verified.add(ev.chunk_id)
                    final_citations.append(ev)

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Validate cross-paper synthesis",
            order=2 + len(analyst_tasks),
            depends_on=[t.id for t in analyst_tasks],
            input_data={"paper_count": len(ordered_analysts)},
        )
        allowed_chunks = {p.chunk_id for p in discovery_out.passages} | {p.chunk_id for p in merged_ev}
        expected_docs_meta = [
            (a.document_id, a.document_title, next((e.original_filename for e in a.evidence if e.original_filename), ""))
            for a in ordered_analysts
        ]
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_qa(
                toolkit,
                answer=answer_text,
                claims=direct_ev,
                evidence=final_citations,
                allowed_chunk_ids=allowed_chunks,
                expected_docs=expected_docs_meta,
            ),
        )
        self._complete_task(
            run,
            rev_task,
            review_out.model_dump(),
            final_citations,
            review_out.summary,
        )

        return (
            {
                "answer": answer_text,
                "direct_evidence": direct_ev,
                "interpretation": interpretation,
                "limitations": limitations,
                "evidence": [e.model_dump() for e in final_citations],
                "reviewer": review_out.model_dump(),
                "analyst_reports": [a.model_dump() for a in ordered_analysts],
            },
            review_out,
        )

    def _exec_paper_comparison(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        docs = toolkit.list_ready_documents(payload.document_ids or None)
        if len(docs) < 2:
            raise AppError(
                "insufficient_papers",
                "At least two extracted ready papers are required for paper comparison.",
                400,
            )
        doc_pairs = [(d.id, d.title or d.original_filename) for d in docs]
        analyses, analyst_tasks = self._run_parallel_structured_analysts(
            run,
            toolkit,
            docs=doc_pairs,
            provider=provider,
            model_name=model_name,
            refresh=payload.refresh_analysis,
            start_order=1,
            depends_on=[],
        )

        comp_task = self._create_task(
            run,
            agent_name="comparison",
            title="Compare structured paper findings",
            order=1 + len(analyst_tasks),
            depends_on=[t.id for t in analyst_tasks],
            input_data={"document_ids": [d[0] for d in doc_pairs]},
        )
        llm_synth = bool((run.scope_json or {}).get("llm_synthesis", True))
        comp_out: ComparisonOutput = self._run_task_with_retry(
            run,
            comp_task,
            lambda: self.comparison_agent.run(
                analyses=analyses,
                provider=provider,
                model=model_name,
                run_llm_synthesis=llm_synth,
            ),
        )
        self._complete_task(
            run,
            comp_task,
            comp_out.model_dump(),
            comp_out.evidence,
            f"Comparison Agent aligned {len(COMPARISON_DIMENSIONS)} dimensions across {len(analyses)} papers.",
        )

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Validate comparison citations & contradictions",
            order=2 + len(analyst_tasks),
            depends_on=[comp_task.id],
            input_data={"document_count": len(analyses)},
        )
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_comparison(
                toolkit, analyses=analyses, comparison=comp_out
            ),
        )
        self._complete_task(
            run,
            rev_task,
            review_out.model_dump(),
            comp_out.evidence,
            review_out.summary,
        )

        # Stage Release 2 PaperComparison write so execute_existing_run / approve_agent_run commits atomically
        title = (run.scope_json or {}).get("title") or f"Comparison ({len(doc_pairs)} papers)"
        return (
            {
                "_staged_comparison": {
                    "title": str(title)[:255],
                    "document_ids": [d[0] for d in doc_pairs],
                    "matrix": comp_out.dimensions,
                },
                **comp_out.model_dump(),
                "reviewer": review_out.model_dump(),
            },
            review_out,
        )

    def _exec_research_gap_discovery(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        disc_task = self._create_task(
            run,
            agent_name="literature_discovery",
            title="Discover project literature for gap analysis",
            order=1,
            input_data={"query": payload.request_text, "document_ids": payload.document_ids},
        )
        discovery_out: DiscoveryOutput = self._run_task_with_retry(
            run,
            disc_task,
            lambda: self.discovery_agent.run(
                toolkit, query=payload.request_text, document_ids=payload.document_ids or None, max_docs=3
            ),
        )
        if not discovery_out.documents:
            raise AppError(
                "no_ready_papers",
                "At least one extracted paper is required before discovering research gaps.",
                409,
            )
        self._complete_task(
            run,
            disc_task,
            discovery_out.model_dump(),
            discovery_out.passages,
            discovery_out.rationale,
        )

        doc_pairs = [(d.document_id, d.document_title) for d in discovery_out.documents]
        analyses, analyst_tasks = self._run_parallel_structured_analysts(
            run,
            toolkit,
            docs=doc_pairs,
            provider=provider,
            model_name=model_name,
            refresh=payload.refresh_analysis,
            start_order=2,
            depends_on=[disc_task.id],
        )

        gap_task = self._create_task(
            run,
            agent_name="research_gap",
            title="Identify contradictions, gaps, questions & hypotheses",
            order=2 + len(analyst_tasks),
            depends_on=[t.id for t in analyst_tasks],
            input_data={"paper_count": len(analyses)},
        )
        gap_out: ResearchGapOutput = self._run_task_with_retry(
            run,
            gap_task,
            lambda: self.gap_agent.run(
                analyses=analyses,
                passages=discovery_out.passages,
                provider=provider,
                model=model_name,
            ),
        )
        self._complete_task(
            run,
            gap_task,
            gap_out.model_dump(),
            gap_out.evidence,
            (
                f"Research Gap Agent proposed {len(gap_out.contradictions)} contradiction(s), "
                f"{len(gap_out.gaps)} gap(s), {len(gap_out.research_questions)} question(s), "
                f"{len(gap_out.hypotheses)} hypothesis(es)."
            ),
        )

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Audit evidence grounding & overstatements",
            order=3 + len(analyst_tasks),
            depends_on=[gap_task.id],
            input_data={"candidate_source": "research_gap"},
        )
        allowed_chunks = (
            {p.chunk_id for p in discovery_out.passages}
            | {ev.chunk_id for a in analyses for ev in a.evidence}
        )
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_gaps(
                toolkit, gap_output=gap_out, allowed_chunk_ids=allowed_chunks
            ),
        )
        self._complete_task(
            run,
            rev_task,
            review_out.model_dump(),
            gap_out.evidence,
            review_out.summary,
        )

        # Stage validated ResearchCandidate rows so execute_existing_run / approve_agent_run persists atomically
        used_model = model_name or getattr(provider, "default_model", None) or "unknown"
        staged_items: list[dict[str, Any]] = []
        mapping = (
            ("contradiction", gap_out.contradictions),
            ("gap", gap_out.gaps),
            ("research_question", gap_out.research_questions),
            ("hypothesis", gap_out.hypotheses),
        )
        for kind_val, group in mapping:
            for item in group:
                staged_items.append(
                    {
                        "kind": kind_val,
                        "title": item["title"][:300],
                        "description": item["description"],
                        "rationale": item.get("rationale"),
                        "document_ids": item.get("document_ids") or [],
                        "citations": item.get("citations") or [],
                    }
                )

        return (
            {
                "_staged_candidates": {
                    "provider": provider.provider_name,
                    "model": used_model,
                    "items": staged_items,
                },
                **gap_out.model_dump(),
                "reviewer": review_out.model_dump(),
            },
            review_out,
        )

    def _exec_literature_review_draft(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        disc_task = self._create_task(
            run,
            agent_name="literature_discovery",
            title="Gather library papers & approved findings",
            order=1,
            input_data={"query": payload.request_text, "document_ids": payload.document_ids},
        )
        discovery_out: DiscoveryOutput = self._run_task_with_retry(
            run,
            disc_task,
            lambda: self.discovery_agent.run(
                toolkit, query=payload.request_text, document_ids=payload.document_ids or None, max_docs=5
            ),
        )
        if not discovery_out.documents:
            raise AppError(
                "no_ready_papers",
                "Upload and extract at least one paper before drafting a literature review.",
                409,
            )
        self._complete_task(
            run,
            disc_task,
            discovery_out.model_dump(),
            discovery_out.passages,
            discovery_out.rationale,
        )

        write_task = self._create_task(
            run,
            agent_name="writing",
            title="Draft structured literature review",
            order=2,
            depends_on=[disc_task.id],
            input_data={"topic": payload.request_text},
        )
        writing_out: WritingOutput = self._run_task_with_retry(
            run,
            write_task,
            lambda: self.writing_agent.run(
                toolkit,
                topic=payload.request_text,
                discovery=discovery_out,
                provider=provider,
                model=model_name,
                requested_title=payload.manuscript_title,
            ),
        )
        self._complete_task(
            run,
            write_task,
            writing_out.model_dump(),
            writing_out.evidence,
            f"Writing Agent drafted '{writing_out.title}' with {len(writing_out.sections)} section(s).",
        )

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Verify draft claim support & inline citations",
            order=3,
            depends_on=[write_task.id],
            input_data={"section_count": len(writing_out.sections)},
        )
        allowed_chunks = {p.chunk_id for p in discovery_out.passages}
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_writing(
                toolkit, writing=writing_out, allowed_chunk_ids=allowed_chunks
            ),
        )
        self._complete_task(
            run,
            rev_task,
            review_out.model_dump(),
            writing_out.evidence,
            review_out.summary,
        )

        return (
            {
                **writing_out.model_dump(),
                "reviewer": review_out.model_dump(),
            },
            review_out,
        )

    def _exec_studio_advisory(
        self,
        run: AgentRun,
        toolkit: ProjectAgentToolkit,
        payload: AgentRunCreateRequest,
        provider: AIProvider,
        model_name: str | None,
    ) -> tuple[dict[str, Any], ReviewerOutput]:
        ds_task = self._create_task(
            run,
            agent_name="dataset",
            title="Audit project dataset profiles & quality readiness",
            order=1,
            input_data={"dataset_ids": payload.dataset_ids},
        )
        ds_out: DatasetAdvisorOutput = self._run_task_with_retry(
            run,
            ds_task,
            lambda: self.dataset_agent.run(toolkit, dataset_ids=payload.dataset_ids or None),
        )
        self._complete_task(run, ds_task, ds_out.model_dump(), [], ds_out.summary)

        exp_task = self._create_task(
            run,
            agent_name="experiment",
            title="Audit planned vs executed experiments",
            order=2,
            depends_on=[ds_task.id],
            input_data={"experiment_ids": payload.experiment_ids},
        )
        exp_out: ExperimentAdvisorOutput = self._run_task_with_retry(
            run,
            exp_task,
            lambda: self.experiment_agent.run(
                toolkit, experiment_ids=payload.experiment_ids or None
            ),
        )
        self._complete_task(run, exp_task, exp_out.model_dump(), [], exp_out.summary)

        analysis_task = self._create_task(
            run,
            agent_name="analysis",
            title="Compute deterministic metrics & statistical summary",
            order=3,
            depends_on=[exp_task.id],
            input_data={
                "primary_metric": payload.primary_metric,
                "experiment_ids": payload.experiment_ids,
            },
        )
        analysis_out: AnalysisAdvisorOutput = self._run_task_with_retry(
            run,
            analysis_task,
            lambda: self.analysis_agent.run(
                toolkit,
                request_text=payload.request_text,
                primary_metric=payload.primary_metric,
                experiment_ids=payload.experiment_ids or None,
                provider=provider,
                model=model_name,
            ),
        )
        self._complete_task(run, analysis_task, analysis_out.model_dump(), [], analysis_out.summary)

        rev_task = self._create_task(
            run,
            agent_name="reviewer",
            title="Verify studio provenance & numeric claim integrity",
            order=4,
            depends_on=[analysis_task.id],
            input_data={"dataset_count": len(ds_out.datasets), "experiment_count": len(exp_out.experiments)},
        )
        review_out: ReviewerOutput = self._run_task_with_retry(
            run,
            rev_task,
            lambda: self.reviewer_agent.review_studio_advisory(
                toolkit,
                dataset_out=ds_out,
                experiment_out=exp_out,
                analysis_out=analysis_out,
            ),
        )
        self._complete_task(run, rev_task, review_out.model_dump(), [], review_out.summary)

        return (
            {
                "dataset_advisor": ds_out.model_dump(),
                "experiment_advisor": exp_out.model_dump(),
                "analysis_advisor": analysis_out.model_dump(),
                "reviewer": review_out.model_dump(),
            },
            review_out,
        )


def agent_workflow_job(db: Session, job: Any, settings: Settings) -> None:
    """Worker handler for `agent_workflow` background jobs."""
    payload_dict = job.payload_json or {}
    run_id = payload_dict.get("run_id")
    raw_req = payload_dict.get("request") or {}
    if not run_id:
        raise ValueError("Missing 'run_id' in agent_workflow job payload.")
    req = AgentRunCreateRequest(**raw_req)
    orchestrator = ResearchOrchestrator(db, settings)
    detail = orchestrator.execute_existing_run(run_id, req, raise_on_failure=False)
    if detail.status == "failed":
        raise RuntimeError(detail.error_message or "Multi-agent workflow failed.")
