import threading
import time
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import build_session_factory
from app.main import create_app
from app.services.agents.contracts import AgentEvidenceItem, WritingDraftSection, WritingOutput
from app.services.agents.orchestrator import cancel_agent_run
from app.services.agents.reviewer import ReviewerAgent
from app.services.agents.tools import ProjectAgentToolkit
from app.services.ai.base import AIProvider, AIProviderError, ProviderHealth
from app.workers.runner import build_default_handlers, process_single_cycle


class SmartMultiAgentStub(AIProvider):
    """Thread-safe prompt-routing stub provider simulating specialized agent responses."""

    provider_name = "ollama"
    default_model = "agent-stub"

    def __init__(self, *, fail_doc_title: str | None = None, track_concurrency: bool = False) -> None:
        self.fail_doc_title = fail_doc_title
        self.track_concurrency = track_concurrency
        self._lock = threading.Lock()
        self.active_analysts = 0
        self.max_concurrent_analysts = 0
        self.prompts: list[str] = []

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="ollama",
            status="available",
            detail="Smart agent stub",
            default_model=self.default_model,
            available_models=[self.default_model],
        )

    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        return "{}"

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self.prompts.append(prompt)

        if self.fail_doc_title and self.fail_doc_title in prompt:
            raise AIProviderError("ai_provider_error", f"Simulated failure for {self.fail_doc_title}", 503)

        if "Paper Analyst Agent" in system_prompt:
            if self.track_concurrency:
                with self._lock:
                    self.active_analysts += 1
                    self.max_concurrent_analysts = max(
                        self.max_concurrent_analysts, self.active_analysts
                    )
                time.sleep(0.08)
                with self._lock:
                    self.active_analysts -= 1
            return {
                "answer": "Paper reports bounded accuracy findings from controlled experiments.",
                "direct_evidence": ["Observed accuracy claim in retrieved passage."],
                "limitations": "Limited to small evaluation split.",
                "cited_ids": ["P1"],
            }

        if "Synthesis Coordinator" in system_prompt:
            return {
                "answer": "Across papers, lab accuracy exceeds field accuracy due to background bias.",
                "direct_evidence": ["Lab accuracy differs from uncontrolled field accuracy."],
                "interpretation": "Domain shift explains the observed variance.",
                "limitations": "Small sample of evaluated models.",
                "cited_ids": ["P1", "P2"],
            }

        if "academic research extractor" in system_prompt:
            if self.track_concurrency:
                with self._lock:
                    self.active_analysts += 1
                    self.max_concurrent_analysts = max(
                        self.max_concurrent_analysts, self.active_analysts
                    )
                time.sleep(0.08)
                with self._lock:
                    self.active_analysts -= 1
            is_first = "ResNet Field" in prompt
            return {
                "objective": {"value": "Evaluate crop disease classification.", "cited_ids": ["P1"]},
                "methodology": {"value": "Fine-tuned CNN" if is_first else "MobileNetV3", "cited_ids": ["P1"]},
                "dataset": {"value": "PlantVillage" if is_first else "FieldPlant", "cited_ids": ["P1"]},
                "model": {"value": "ResNet-50" if is_first else "MobileNetV3", "cited_ids": ["P1"]},
                "metrics": {"value": "Accuracy", "cited_ids": ["P1"]},
                "results": {"value": "97% lab / 61% field" if is_first else "92% field", "cited_ids": ["P1"]},
                "limitations": {"value": "Lab domain bias" if is_first else "Nighttime lighting", "cited_ids": ["P1"]},
                "future_work": {"value": None, "cited_ids": []},
            }

        if "Comparison Agent" in system_prompt:
            return {
                "similarities": ["Both target automated leaf disease diagnosis."],
                "differences": ["ResNet-50 was trained on lab splits while MobileNetV3 used field images."],
                "contradictions": [
                    {
                        "title": "Lab vs Field Performance Reversal",
                        "description": "ResNet drops to 61% in the field while MobileNetV3 reaches 92%.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
            }

        if "synthesis assistant" in system_prompt:
            return {
                "contradictions": [
                    {
                        "title": "Lab vs Field Accuracy Disagreement",
                        "description": "ResNet-50 falls to 61% on field photos while MobileNetV3 holds 92%.",
                        "rationale": "Dataset domain differences.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
                "gaps": [
                    {
                        "title": "Nocturnal field generalization",
                        "description": "Neither study benchmarks low-light field robustness.",
                        "rationale": "Stated limitation in MobileNetV3 paper.",
                        "cited_ids": ["P2"],
                    }
                ],
                "research_questions": [
                    {
                        "title": "Can domain adaptation close the lab-to-field gap for ResNet-50?",
                        "description": "Tests whether unsupervised adaptation recovers field accuracy.",
                        "rationale": "ResNet dropped 36pp out-of-domain.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
                "hypotheses": [
                    {
                        "title": "Field augmentation closes >50% of domain drop.",
                        "description": "Training ResNet with field backgrounds improves field accuracy.",
                        "rationale": "Grounded in PlantVillage background bias.",
                        "cited_ids": ["P1"],
                    }
                ],
            }

        if "Academic Writing Agent" in system_prompt:
            return {
                "title": "Field Generalization in Crop Disease Vision",
                "sections": [
                    {
                        "section_type": "related_work",
                        "title": "Related Work & Synthesis",
                        "content": "Prior evaluations show sharp lab-to-field domain shifts across CNN baselines.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
                "limitations": ["Reviewed studies cover two primary datasets."],
            }

        return {}


def _make_pdf(text: str, *, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    page = doc.new_page()
    page.insert_text((60, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def _drain(settings: Settings) -> None:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            session_factory,
            worker_id="ma-test-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            pass
    finally:
        engine.dispose()


def test_all_five_orchestrated_workflows_concurrency_and_persistence(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    proj_a = client.post("/api/projects", json={"name": "Agentic Crop Lab"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Isolated Lab B"}).json()["id"]

    d1 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "resnet.pdf",
                _make_pdf(
                    "ResNet Field study: trained on PlantVillage reaching 97% lab accuracy and 61% field accuracy.",
                    title="ResNet Field Study",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    d2 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "mobilenet.pdf",
                _make_pdf(
                    "MobileNetV3 study: trained on FieldPlant reaching 92% field accuracy; nighttime lighting is a limitation.",
                    title="MobileNetV3 Field Study",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    d_b = client.post(
        f"/api/projects/{proj_b}/documents",
        files={
            "file": (
                "secret_b.pdf",
                _make_pdf("Confidential Project B crop secrets.", title="Project B Paper"),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)

    stub = SmartMultiAgentStub(track_concurrency=True)
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: stub)

    # Workflow A: Single-paper Q&A -> PaperAnalyst + Reviewer
    wf_a = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "What field accuracy did ResNet reach?",
            "document_ids": [d1],
        },
    )
    assert wf_a.status_code == 201
    ra = wf_a.json()
    assert ra["status"] == "completed"
    assert ra["validation_status"] == "passed"
    assert [t["agent_name"] for t in ra["tasks"]] == ["paper_analyst", "reviewer"]

    # Workflow B: Multi-paper synthesis -> Discovery + concurrent PaperAnalysts + Reviewer
    wf_b = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "multi_paper_synthesis",
            "request_text": "Compare lab vs field accuracy across studies",
            "document_ids": [d1, d2],
        },
    )
    assert wf_b.status_code == 201
    rb = wf_b.json()
    assert rb["status"] == "completed"
    assert rb["validation_status"] == "passed"
    assert [t["agent_name"] for t in rb["tasks"]] == [
        "literature_discovery",
        "paper_analyst",
        "paper_analyst",
        "reviewer",
    ]
    assert stub.max_concurrent_analysts >= 2

    # Workflow C: Paper comparison -> PaperAnalysts + Comparison + Reviewer
    wf_c = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "paper_comparison",
            "request_text": "Compare ResNet and MobileNetV3",
            "document_ids": [d1, d2],
        },
    )
    assert wf_c.status_code == 201
    rc = wf_c.json()
    assert rc["status"] == "completed"
    assert rc["validation_status"] == "passed"
    assert "comparison" in [t["agent_name"] for t in rc["tasks"]]
    assert len(rc["result"]["contradictions"]) == 1

    # Workflow D: Research-gap discovery -> Discovery + PaperAnalysts (cached) + ResearchGap + Reviewer
    wf_d = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "research_gap_discovery",
            "request_text": "Identify field robustness gaps",
            "document_ids": [d1, d2],
        },
    )
    assert wf_d.status_code == 201
    rd = wf_d.json()
    assert rd["status"] == "completed"
    assert "research_gap" in [t["agent_name"] for t in rd["tasks"]]
    assert len(rd["result"]["gaps"]) == 1
    assert len(rd["result"]["research_questions"]) == 1

    # Workflow E: Literature review drafting -> Discovery + Writing + Reviewer -> Editable Manuscript
    wf_e = client.post(
        f"/api/projects/{proj_a}/manuscripts/draft-review",
        json={
            "topic": "Field Generalization in Crop Vision",
            "document_ids": [d1, d2],
            "title": "Agentic Field Review",
        },
    )
    assert wf_e.status_code == 201
    re_data = wf_e.json()
    assert re_data["agent_run"]["status"] == "completed"
    assert re_data["agent_run"]["validation_status"] == "passed"
    ms = re_data["manuscript"]
    assert ms["title"] == "Agentic Field Review"
    assert ms["citation_audit"]["all_citations_valid"] is True
    assert len(ms["citation_audit"]["resolved_references"]) >= 1

    # Project isolation check: Project A agents cannot access Project B documents
    cross = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "Leak project B?",
            "document_ids": [d_b],
        },
    )
    assert cross.status_code == 404

    # Restart persistence check
    app2 = create_app(test_settings)
    with TestClient(app2) as c2:
        runs_list = c2.get(f"/api/projects/{proj_a}/agents/runs").json()
        assert runs_list["total"] >= 5


def test_agent_failure_handling_cancellation_and_reviewer_flags(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    proj_a = client.post("/api/projects", json={"name": "Failure & Review Lab"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "External Project B"}).json()["id"]

    d1 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("good.pdf", _make_pdf("ResNet Field accuracy 97%.", title="ResNet Field Good"), "application/pdf")},
    ).json()["id"]
    d2 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("fail.pdf", _make_pdf("BrokenTarget paper text.", title="BrokenTarget"), "application/pdf")},
    ).json()["id"]
    d_b = client.post(
        f"/api/projects/{proj_b}/documents",
        files={"file": ("ext.pdf", _make_pdf("External project paper.", title="External B"), "application/pdf")},
    ).json()["id"]
    _drain(test_settings)

    # Subtask failure must mark task and run as 'failed', NEVER 'completed'
    failing_stub = SmartMultiAgentStub(fail_doc_title="BrokenTarget")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: failing_stub)

    failed_run = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "paper_comparison",
            "request_text": "Compare with broken paper",
            "document_ids": [d1, d2],
        },
    )
    assert failed_run.status_code == 201
    fr = failed_run.json()
    assert fr["status"] == "failed"
    assert fr["validation_status"] == "failed"
    assert any(t["status"] == "failed" for t in fr["tasks"])

    # Verify Reviewer explicitly flags unsupported claims, overstatements, and cross-project mismatches
    _eng, session_factory = build_session_factory(test_settings)
    try:
        with session_factory() as db:
            toolkit = ProjectAgentToolkit(db, proj_a)
            reviewer = ReviewerAgent()

            qa_bad = reviewer.review_qa(
                toolkit,
                answer="This proves conclusively that our method never fails.",
                claims=["Unsupported claim"],
                evidence=[
                    AgentEvidenceItem(
                        chunk_id="fake-chunk",
                        document_id=d_b,
                        document_title="External B",
                        page_index=0,
                        page_number=1,
                        quoted_excerpt="External",
                    )
                ],
                allowed_chunk_ids={"allowed-chunk-only"},
            )
            assert qa_bad.validation_status == "failed"
            cats = {i.category for i in qa_bad.issues}
            assert "citation_mismatch" in cats
            assert "overstatement" in cats

            draft_bad = reviewer.review_writing(
                toolkit,
                writing=WritingOutput(
                    title="Bad Draft",
                    sections=[
                        WritingDraftSection(
                            section_type="related_work",
                            title="Draft",
                            content=f"Citing cross-project paper [@cite:{d_b}|p.1] without permission.",
                        )
                    ],
                    cited_document_ids=[d_b],
                ),
            )
            assert draft_bad.validation_status == "failed"
            assert any(i.category == "citation_mismatch" for i in draft_bad.issues)

            # Verify cancellation updates run & pending tasks cleanly
            from app.models.agents import AgentRun, AgentTask
            from app.db.base import utc_now

            now = utc_now()
            run_row = AgentRun(
                project_id=proj_a,
                workflow_type="multi_paper_synthesis",
                request_text="Cancel test",
                scope_json={},
                plan_json=[],
                status="running",
                validation_status="pending",
                provider="ollama",
                created_at=now,
                updated_at=now,
            )
            db.add(run_row)
            db.flush()
            task_row = AgentTask(
                run_id=run_row.id,
                project_id=proj_a,
                agent_name="paper_analyst",
                title="Pending task",
                task_order=1,
                depends_on_json=[],
                input_json={},
                evidence_json=[],
                status="pending",
                created_at=now,
                updated_at=now,
            )
            db.add(task_row)
            db.commit()

            cancelled = cancel_agent_run(db, run_row.id)
            assert cancelled.status == "cancelled"
            assert cancelled.tasks[0].status == "cancelled"
    finally:
        _eng.dispose()


def test_hosted_provider_orchestration_compatibility(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    """Verify hosted-provider configuration and orchestration routing work cleanly."""
    test_settings.hosted_api_base_url = "https://api.example.test/v1"
    test_settings.hosted_api_key = "sk-test-secret"
    test_settings.hosted_model = "gpt-test-mini"

    providers = client.get("/api/ai/providers").json()["providers"]
    hosted_info = next(p for p in providers if p["provider"] == "hosted")
    assert hosted_info["status"] == "available"
    assert hosted_info["default_model"] == "gpt-test-mini"

    proj_id = client.post("/api/projects", json={"name": "Hosted Route Check"}).json()["id"]
    doc_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={"file": ("hosted.pdf", _make_pdf("Hosted provider benchmark paper.", title="Hosted Paper"), "application/pdf")},
    ).json()["id"]
    _drain(test_settings)

    def _fake_chat(self, prompt: str, *, system_prompt: str = "", model: str | None = None, json_mode: bool = True) -> str:
        assert self.api_key == "sk-test-secret"
        return '{"answer": "Hosted benchmark reported.", "direct_evidence": ["Hosted provider benchmark paper."], "limitations": null, "cited_ids": ["P1"]}'

    monkeypatch.setattr("app.services.ai.hosted.HostedAPIProvider._chat_completion", _fake_chat)

    res = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "What does the benchmark paper report?",
            "document_ids": [doc_id],
            "provider": "hosted",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "completed"
    assert data["provider"] == "hosted"
    assert data["model"] == "gpt-test-mini"
    assert data["validation_status"] == "passed"


def test_agent_async_worker_execution_and_approval_checkpoint(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    """Verify background worker queueing (`execute_async`) and `waiting_for_approval` gate."""
    proj_id = client.post("/api/projects", json={"name": "Async & Approval Lab"}).json()["id"]
    d1 = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "resnet.pdf",
                _make_pdf(
                    "ResNet Field study: 97% lab accuracy and 61% field accuracy.",
                    title="ResNet Field Study",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    d2 = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "mobilenet.pdf",
                _make_pdf(
                    "MobileNetV3 study: 92% field accuracy; nighttime lighting limitation.",
                    title="MobileNetV3 Field Study",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)

    stub = SmartMultiAgentStub(track_concurrency=False)
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: stub)

    # 1. Enqueue Workflow D with execute_async=True & require_approval=True
    queued_res = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "research_gap_discovery",
            "request_text": "Identify crop vision generalization gaps",
            "document_ids": [d1, d2],
            "execute_async": True,
            "require_approval": True,
        },
    )
    assert queued_res.status_code == 201
    queued = queued_res.json()
    assert queued["status"] == "queued"
    assert any(ev["event_type"] == "run_queued" for ev in queued["events"])
    run_id = queued["id"]

    # 2. Drain worker -> runs workflow cleanly and pauses at waiting_for_approval
    _drain(test_settings)
    paused_res = client.get(f"/api/agent-runs/{run_id}")
    assert paused_res.status_code == 200
    paused = paused_res.json()
    assert paused["status"] == "waiting_for_approval"
    assert paused["validation_status"] == "passed"
    assert any(ev["event_type"] == "approval_requested" for ev in paused["events"])
    # Staged gaps must NOT be committed to ResearchCandidate table before researcher approval
    pre_insights = client.get(f"/api/projects/{proj_id}/insights").json()
    assert pre_insights["total"] == 0

    # 3. Approve -> persists staged candidates & transitions to completed
    approved_res = client.post(f"/api/agent-runs/{run_id}/approve")
    assert approved_res.status_code == 200
    approved = approved_res.json()
    assert approved["status"] == "completed"
    assert len(approved["result"]["candidate_ids"]) >= 1
    assert "_staged_candidates" not in approved["result"]
    assert any(ev["event_type"] == "run_approved" for ev in approved["events"])

    post_insights = client.get(f"/api/projects/{proj_id}/insights").json()
    assert post_insights["total"] == len(approved["result"]["candidate_ids"])
    expected_total = post_insights["total"]

    # 4. Launch async paper_comparison with require_approval=True then Reject/Cancel -> no commit
    comp_queued = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "paper_comparison",
            "request_text": "Compare models with approval gate",
            "document_ids": [d1, d2],
            "execute_async": True,
            "require_approval": True,
        },
    ).json()
    assert comp_queued["status"] == "queued"
    _drain(test_settings)
    comp_paused = client.get(f"/api/agent-runs/{comp_queued['id']}").json()
    assert comp_paused["status"] == "waiting_for_approval"
    assert client.get(f"/api/projects/{proj_id}/comparisons").json()["total"] == 0

    rejected = client.post(f"/api/agent-runs/{comp_queued['id']}/cancel").json()
    assert rejected["status"] == "cancelled"
    assert client.get(f"/api/projects/{proj_id}/comparisons").json()["total"] == 0
    assert client.get(f"/api/projects/{proj_id}/insights").json()["total"] == expected_total
