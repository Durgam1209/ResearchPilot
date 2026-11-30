import io
import json
import textwrap
from datetime import timedelta
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.base import utc_now
from app.db.session import build_session_factory
from app.models.agents import AgentRun, AgentTask
from app.models.job import ProcessingJob
from app.services.agents.contracts import AgentEvidenceItem, ComparisonOutput, PaperAnalystOutput
from app.services.agents.orchestrator import ResearchOrchestrator, recover_orphaned_agent_runs
from app.services.agents.reviewer import ReviewerAgent
from app.services.agents.tools import ProjectAgentToolkit
from app.services.ai.base import AIProvider, AIProviderError, ProviderHealth
from app.services.ai.ollama import OllamaProvider
from app.services.ai.telemetry import clear_inference_telemetry, get_inference_telemetry_summary
from app.services.extraction import _clean_extracted_pdf_text
from app.services.retrieval import retrieve_evidence, retrieve_structured_analysis_evidence
from app.workers.queue import recover_stale_jobs
from app.workers.runner import build_default_handlers, process_single_cycle


def _make_pdf(pages: list[str], *, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    for text in pages:
        page = doc.new_page()
        wrapped = "\n".join(textwrap.fill(line, width=76) for line in text.splitlines())
        page.insert_text((50, 64), wrapped)
    raw = doc.tobytes()
    doc.close()
    return raw


def _drain(settings: Settings) -> None:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            session_factory,
            worker_id="p4-regression-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            pass
    finally:
        engine.dispose()


class GroundedTTATestProvider(AIProvider):
    """Test provider inspecting strict per-paper evidence isolation and attribution."""

    provider_name = "ollama"
    default_model = "tta-regression-stub"

    def __init__(self, *, mode: str = "accurate", simulate_error: Exception | None = None) -> None:
        self.mode = mode
        self.simulate_error = simulate_error
        self.prompts: list[str] = []

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="ollama",
            status="available",
            detail="Regression stub",
            default_model=self.default_model,
            available_models=[self.default_model],
        )

    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        return ""

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        if self.simulate_error is not None:
            raise self.simulate_error
        self.prompts.append(prompt)

        if self.mode == "empty_answer" and "Paper Analyst Agent" in system_prompt:
            return {"answer": "", "direct_evidence": [], "limitations": None, "cited_ids": []}

        if "Paper Analyst Agent" in system_prompt:
            if "tent" in prompt.lower() and "1015_tent" in prompt.lower():
                if self.mode == "misattribute_tent_rotation":
                    return {
                        "answer": "Tent uses a rotation estimation task.",
                        "direct_evidence": ["Tent uses rotation estimation."],
                        "limitations": None,
                        "cited_ids": ["P1"],
                    }
                if self.mode == "missing_fact":
                    return {
                        "answer": "Not established by the retrieved evidence.",
                        "direct_evidence": [],
                        "limitations": "Not established by the retrieved evidence.",
                        "cited_ids": [],
                    }
                return {
                    "answer": (
                        "Tent proposes fully test-time adaptation by entropy minimization on target predictions, "
                        "estimating normalization statistics and updating channel-wise affine parameters (gamma, beta)."
                    ),
                    "direct_evidence": [
                        "Minimizes prediction entropy as an unsupervised objective during testing.",
                        "Updates normalization statistics and affine parameters batch-by-batch.",
                    ],
                    "method_roles": {
                        "proposed": ["Test entropy minimization with normalization & affine modulation"],
                        "related_or_baselines": ["TTT (Sun et al.) joint self-supervised training"],
                    },
                    "limitations": "Requires batched target predictions to avoid collapse.",
                    "cited_ids": ["P1", "P2"],
                }
            if "improved test-time adaptation" in prompt.lower() or "itta" in prompt.lower():
                return {
                    "answer": (
                        "ITTA proposes a learnable consistency loss and adaptive parameters for domain generalization, "
                        "whereas prior work original TTT [59] uses a rotation estimation auxiliary task."
                    ),
                    "direct_evidence": [
                        "ITTA uses a learnable consistency loss.",
                        "Original TTT [59] uses rotation estimation (distinct from ITTA).",
                    ],
                    "method_roles": {
                        "proposed": ["Learnable consistency loss with adaptive parameters"],
                        "related_or_baselines": ["Original TTT [59] (rotation estimation)"],
                    },
                    "limitations": "Learnable consistency alignment assumptions discussed on page 8.",
                    "cited_ids": ["P1", "P2"],
                }

        if "Synthesis Coordinator" in system_prompt:
            if self.mode == "misattribute_tent_rotation":
                return {
                    "answer": "Tent uses a rotation estimation task.",
                    "direct_evidence": ["Tent uses rotation estimation."],
                    "interpretation": "Cross-paper confusion test.",
                    "limitations": None,
                    "cited_ids": ["P1", "P3"],
                }
            return {
                "answer": (
                    "Tent adapts via entropy minimization updating normalization statistics and channel-wise affine parameters, "
                    "ITTA proposes a learnable consistency loss, and original TTT [59] uses rotation estimation."
                ),
                "direct_evidence": [
                    "Tent updates normalization statistics and affine parameters via entropy minimization.",
                    "ITTA proposes learnable consistency; original TTT [59] uses rotation estimation.",
                ],
                "interpretation": "Methods have distinct adaptation objectives and updated parameters.",
                "limitations": None,
                "cited_ids": ["P1", "P3"],
            }

        if "academic research extractor" in system_prompt:
            if "1015_tent" in prompt.lower() or "fully test-time adaptation by entropy" in prompt.lower():
                return {
                    "objective": {"value": "Adapt trained models online during testing without source data.", "cited_ids": ["P1"]},
                    "methodology": {"value": "Fully test-time adaptation via test entropy minimization (Tent).", "cited_ids": ["P1"]},
                    "adaptation_objective": {"value": "Minimize prediction Shannon entropy H(y_hat).", "cited_ids": ["P2"]},
                    "parameters_updated": {"value": "Batch normalization statistics and channel-wise affine parameters.", "cited_ids": ["P2"]},
                    "model": {"value": "ResNet-26 and ResNet-50 with BatchNorm.", "cited_ids": ["P3"]},
                    "procedure": {"value": "Forward-pass batch stats estimation and entropy backward step on affine params.", "cited_ids": ["P2"]},
                    "dataset": {"value": "CIFAR-10-C, CIFAR-100-C, ImageNet-C, SVHN->MNIST.", "cited_ids": ["P3"]},
                    "metrics": {"value": "Classification error rate (%).", "cited_ids": ["P3"]},
                    "results": {"value": "Reaches 44.0% error on corrupted benchmarks in one epoch.", "cited_ids": ["P3"]},
                    "reported_benefits": {"value": "Source-free adaptation modifying <1% of parameters.", "cited_ids": ["P2"]},
                    "limitations": {"value": "*Corresponding authors: equal contribution work at Adobe.", "cited_ids": ["P1"]},
                    "failure_cases_and_assumptions": {"value": "Assumes batched predictions rather than single degenerate samples.", "cited_ids": ["P2"]},
                    "future_work": {"value": None, "cited_ids": []},
                }
            return {
                "objective": {"value": "Improve test-time adaptation for domain generalization.", "cited_ids": ["P1"]},
                "methodology": {"value": "Learnable consistency loss with adaptive parameters (ITTA).", "cited_ids": ["P1"]},
                "adaptation_objective": {"value": "Learnable consistency loss aligned with main classification.", "cited_ids": ["P1"]},
                "parameters_updated": {"value": "Additional adaptive feature-extractor parameters.", "cited_ids": ["P2"]},
                "model": {"value": "ResNet backbone on PACS and OfficeHome.", "cited_ids": ["P2"]},
                "procedure": {"value": "Adjust adaptive parameters via learnable test-time objective.", "cited_ids": ["P2"]},
                "dataset": {"value": "PACS and OfficeHome domain generalization benchmarks.", "cited_ids": ["P2"]},
                "metrics": {"value": "Accuracy (%).", "cited_ids": ["P2"]},
                "results": {"value": "83.0% average accuracy on PACS.", "cited_ids": ["P2"]},
                "reported_benefits": {"value": "Avoids heuristic auxiliary tasks such as rotation estimation.", "cited_ids": ["P2"]},
                "limitations": {"value": "Sensitive if auxiliary loss misaligns with main task.", "cited_ids": ["P3"]},
                "failure_cases_and_assumptions": {"value": "Depends on alignment with classification loss.", "cited_ids": ["P3"]},
                "future_work": {"value": None, "cited_ids": []},
            }

        if "Comparison Agent" in system_prompt:
            return {
                "scientific_summary": "Tent adapts via entropy minimization on BN affine parameters while ITTA uses learnable consistency.",
                "similarities": ["Both perform test-time adaptation without target labels."],
                "differences": [
                    "Tent uses entropy minimization on affine params; ITTA uses learnable consistency (unlike original TTT rotation estimation)."
                ],
                "contradictions": [],
            }
        return {}


def _seed_tent_and_itta(client: TestClient, test_settings: Settings) -> tuple[str, str, str]:
    proj_id = client.post("/api/projects", json={"name": "Reliable TTA Suite"}).json()["id"]
    tent_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "1015_tent_fully_test_time_adaptatio.pdf",
                _make_pdf(
                    [
                        "TENT: FULLY TEST-TIME ADAPTATION BY ENTROPY MINIMIZATION. Abstract: We propose to adapt by test entropy minimization without source data.",
                        "Section 3 Method: Entropy is an unsupervised objective. Tent normalizes features and optimizes channel-wise affine parameters gamma and beta while fixing theta.",
                        "Section 4 Experiments: Evaluated on CIFAR-10-C, CIFAR-100-C, ImageNet-C with ResNet-26/ResNet-50 reaching 44.0% error. Requires batched predictions to avoid collapse.",
                    ],
                    title="Tent: Fully Test-Time Adaptation by Entropy Minimization",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    itta_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "Chen_ITTA_CVPR_2023.pdf",
                _make_pdf(
                    [
                        "Improved Test-Time Adaptation for Domain Generalization (ITTA). *Corresponding authors: Chen et al. We propose a learnable consistency loss.",
                        "Experiments on PACS and OfficeHome benchmarks achieve 83.0% accuracy. Previous original TTT [59] uses a rotation estimation auxiliary task, unlike our learnable consistency.",
                        "Section 5.4 Limitation: Auxiliary objective can degrade performance if not aligned with main classification task.",
                    ],
                    title="Improved Test-Time Adaptation for Domain Generalization",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)
    return proj_id, tent_id, itta_id


def test_a_and_e_tent_attribution_and_missing_evidence(client: TestClient, test_settings: Settings, monkeypatch) -> None:
    cleaned = _clean_extracted_pdf_text('optimizes channel-wise af\ufb01ne <latexit sha1_base64="abc">xyz</latexit> parameters')
    assert "affine" in cleaned and "<latexit" not in cleaned
    proj_id, tent_id, _itta_id = _seed_tent_and_itta(client, test_settings)
    stub = GroundedTTATestProvider(mode="accurate")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: stub)

    res = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "What is Tent's adaptation objective and which parameters are updated?",
            "document_ids": [tent_id],
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "completed"
    assert data["validation_status"] == "passed"
    ans = data["result"]["answer"].lower()
    assert "entropy minimization" in ans
    assert "affine" in ans
    assert "rotation estimation" not in ans
    assert all(ev["document_id"] == tent_id and ev["original_filename"] for ev in data["result"]["evidence"])

    # Test E: Missing evidence explicitly admitted
    stub_missing = GroundedTTATestProvider(mode="missing_fact")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: stub_missing)
    res_missing = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "Does Tent report TPU v5 power wattage?",
            "document_ids": [tent_id],
        },
    )
    assert res_missing.status_code == 201
    assert "not established by the retrieved evidence" in res_missing.json()["result"]["answer"].lower()


def test_b_c_d_balanced_retrieval_cross_paper_and_reviewer_attribution(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    proj_id, tent_id, itta_id = _seed_tent_and_itta(client, test_settings)

    # Retrieval test: ITTA-heavy query across [tent_id, itta_id] must NOT crowd out Tent or miss ligatures ("affine")
    engine, SessionLocal = build_session_factory(test_settings)
    try:
        with SessionLocal() as db:
            hits = retrieve_evidence(
                db,
                proj_id,
                "Compare learnable consistency domain generalization rotation estimation affine",
                document_ids=[tent_id, itta_id],
                limit=6,
            )
            hit_docs = {h.document_id for h in hits}
            assert tent_id in hit_docs and itta_id in hit_docs
            assert all(h.original_filename and h.chunk_id and h.page_number >= 1 for h in hits)

            struct_hits = retrieve_structured_analysis_evidence(db, proj_id, tent_id, limit=6)
            assert any(h.page_number >= 2 for h in struct_hits)

            # Test D: Reviewer must catch Tent-vs-ITTA rotation misattribution
            toolkit = ProjectAgentToolkit(db, proj_id, test_settings)
            tent_ev = AgentEvidenceItem(
                chunk_id="c-tent",
                document_id=tent_id,
                document_title="Tent: Fully Test-Time Adaptation by Entropy Minimization",
                original_filename="1015_tent_fully_test_time_adaptatio.pdf",
                page_index=1,
                page_number=2,
                quoted_excerpt="Entropy is an unsupervised objective optimizing channel-wise affine parameters.",
            )
            itta_ev = AgentEvidenceItem(
                chunk_id="c-itta",
                document_id=itta_id,
                document_title="Improved Test-Time Adaptation for Domain Generalization",
                original_filename="Chen_ITTA_CVPR_2023.pdf",
                page_index=1,
                page_number=2,
                quoted_excerpt="Previous original TTT [59] uses a rotation estimation task.",
            )
            review_bad = ReviewerAgent().review_qa(
                toolkit,
                answer="Tent uses a rotation estimation task during testing.",
                claims=["Tent uses rotation estimation."],
                evidence=[tent_ev, itta_ev],
                allowed_chunk_ids={"c-tent", "c-itta"},
            )
            assert review_bad.validation_status == "failed"
            assert any(i.category == "attribution_mismatch" for i in review_bad.issues)
    finally:
        engine.dispose()

    # Test B & C: Full comparison + synthesis keep independent attribution and strip metadata noise
    stub = GroundedTTATestProvider(mode="accurate")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: stub)
    monkeypatch.setattr("app.services.release2.get_ai_provider", lambda _s, _p=None: stub)

    comp = client.post(
        f"/api/projects/{proj_id}/compare",
        json={"document_ids": [tent_id, itta_id], "title": "Tent vs ITTA"},
    )
    assert comp.status_code == 201
    dims = {row["dimension"]: {c["document_id"]: c for c in row["cells"]} for row in comp.json()["dimensions"]}
    # 12 comparison dimensions covered
    assert "adaptation_objective" in dims and "parameters_updated" in dims and "failure_cases_and_assumptions" in dims
    # Author footnote injected into Tent's limitations must be stripped
    assert dims["limitations"][tent_id]["status"] == "not_identified"
    # Every identified cell cites ONLY its own document_id
    for row in comp.json()["dimensions"]:
        for cell in row["cells"]:
            for cit in cell["citations"]:
                assert cit["document_id"] == cell["document_id"]

    # Cross-paper synthesis passes cleanly and preserves distinct objectives
    synth = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "multi_paper_synthesis",
            "request_text": "Compare Tent and ITTA objectives and distinguish original TTT rotation estimation.",
            "document_ids": [tent_id, itta_id],
        },
    )
    assert synth.status_code == 201
    sdata = synth.json()
    assert sdata["validation_status"] == "passed"
    assert "entropy minimization" in sdata["result"]["answer"].lower()
    assert "learnable consistency" in sdata["result"]["answer"].lower()


def test_f_and_g_agent_lifecycle_failures_recovery_completion_and_logs(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    proj_id, tent_id, _ = _seed_tent_and_itta(client, test_settings)

    # Test F1: Simulated Ollama timeout reaches Failed state with actionable error & logs
    timeout_stub = GroundedTTATestProvider(
        simulate_error=AIProviderError("ai_provider_timeout", "Ollama timed out after 30s", 504)
    )
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: timeout_stub)
    res_to = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={"workflow_type": "single_paper_qa", "request_text": "Analyze Tent.", "document_ids": [tent_id]},
    )
    assert res_to.status_code == 201
    assert res_to.json()["status"] == "failed"
    assert "timed out" in (res_to.json()["error_message"] or "").lower()
    runs_after_to = client.get(f"/api/projects/{proj_id}/agents/runs").json()["items"]
    assert runs_after_to[0]["status"] == "failed"
    assert "timed out" in runs_after_to[0]["error_message"].lower()

    logs = client.get(f"/api/agent-runs/{runs_after_to[0]['id']}/logs")
    assert logs.status_code == 200
    assert any("run_failed" in ln for ln in logs.json()["log_lines"])

    # Test F2: Empty answer must never mark Completed
    empty_stub = GroundedTTATestProvider(mode="empty_answer")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: empty_stub)
    res_empty = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "Empty response guard check",
            "document_ids": [tent_id],
            "execute_async": True,
        },
    )
    run_empty_id = res_empty.json()["id"]
    _drain(test_settings)
    detail_empty = client.get(f"/api/agent-runs/{run_empty_id}").json()
    assert detail_empty["status"] == "failed"
    assert "empty" in detail_empty["error_message"].lower()

    # Test F3: Stale lease expiry recovers stuck running AgentRun -> failed
    engine, SessionLocal = build_session_factory(test_settings)
    try:
        with SessionLocal() as db:
            old_t = utc_now() - timedelta(minutes=15)
            stale_run = AgentRun(
                project_id=proj_id,
                workflow_type="single_paper_qa",
                request_text="Stuck run",
                scope_json={"document_ids": [tent_id]},
                plan_json=[],
                status="running",
                validation_status="pending",
                provider="ollama",
                created_at=old_t,
                started_at=old_t,
                updated_at=old_t,
            )
            db.add(stale_run)
            db.flush()
            db.add(
                ProcessingJob(
                    project_id=proj_id,
                    job_type="agent_workflow",
                    status="running",
                    attempts=1,
                    max_attempts=1,
                    payload_json={"run_id": stale_run.id},
                    worker_id="dead-worker",
                    lease_expires_at=old_t,
                    created_at=old_t,
                    started_at=old_t,
                    updated_at=old_t,
                )
            )
            db.commit()
            assert recover_stale_jobs(db) == 1
            db.refresh(stale_run)
            assert stale_run.status == "failed"
            assert "lease expired" in (stale_run.error_message or "").lower()
    finally:
        engine.dispose()

    # Test G: Async completion persists answer, stage, elapsed_ms, and deduplicates rapid repeat submission
    good_stub = GroundedTTATestProvider(mode="accurate")
    monkeypatch.setattr("app.services.agents.orchestrator.get_ai_provider", lambda _s, _p=None: good_stub)
    launch1 = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "Async deduplication completion test",
            "document_ids": [tent_id],
            "execute_async": True,
        },
    ).json()
    launch2 = client.post(
        f"/api/projects/{proj_id}/agents/runs",
        json={
            "workflow_type": "single_paper_qa",
            "request_text": "Async deduplication completion test",
            "document_ids": [tent_id],
            "execute_async": True,
        },
    ).json()
    assert launch1["id"] == launch2["id"]
    _drain(test_settings)
    done = client.get(f"/api/agent-runs/{launch1['id']}").json()
    assert done["status"] == "completed"
    assert done["current_stage"] == "completed"
    assert done["elapsed_ms"] is not None
    assert "entropy minimization" in done["result"]["answer"].lower()


def test_h_ollama_streaming_telemetry_and_competing_model_eviction(test_settings: Settings, monkeypatch) -> None:
    clear_inference_telemetry()
    seen_calls: list[tuple[str, Any]] = []

    class _FakeResp:
        def __init__(self, body_bytes: bytes) -> None:
            self._lines = body_bytes.splitlines(keepends=True)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return b"".join(self._lines)

        def __iter__(self):
            return iter(self._lines)

    def _fake_urlopen(req, timeout=30):
        url = req.full_url
        data = json.loads(req.data.decode()) if req.data else None
        seen_calls.append((url, data))
        if url.endswith("/api/ps"):
            return _FakeResp(json.dumps({"models": [{"name": "llama3.2:latest"}]}).encode())
        if data and data.get("keep_alive") == 0:
            return _FakeResp(b'{"done":true}\n')
        if url.endswith("/api/generate"):
            ndjson = (
                json.dumps({"response": '{"answer": "ok"', "done": False}) + "\n"
                + json.dumps({
                    "response": "}",
                    "done": True,
                    "prompt_eval_count": 42,
                    "eval_count": 12,
                    "load_duration": 100_000_000,
                    "prompt_eval_duration": 250_000_000,
                    "eval_duration": 600_000_000,
                }) + "\n"
            ).encode()
            return _FakeResp(ndjson)
        return _FakeResp(b"{}")

    monkeypatch.setattr("app.services.ai.ollama.urlopen", _fake_urlopen)
    provider = OllamaProvider(test_settings)
    out = provider.generate_structured("Extract", model="llama3.2:1b")
    assert out == {"answer": "ok"}
    # Verified competing llama3.2:latest was evicted with keep_alive=0 before loading llama3.2:1b
    assert any(
        isinstance(d, dict) and d.get("model") == "llama3.2:latest" and d.get("keep_alive") == 0
        for _u, d in seen_calls
    )
    tel = get_inference_telemetry_summary()
    assert tel["total_calls"] == 1
    assert tel["recent_calls"][0]["load_duration_ms"] == 100.0
    assert tel["recent_calls"][0]["prompt_eval_ms"] == 250.0
    assert tel["recent_calls"][0]["ttft_ms"] is not None
