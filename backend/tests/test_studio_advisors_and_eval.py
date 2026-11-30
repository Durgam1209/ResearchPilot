import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import build_session_factory
from app.services.agents.contracts import (
    AnalysisAdvisorOutput,
    DatasetAdvisorOutput,
    ExperimentAdvisorOutput,
    PaperAnalystOutput,
)
from app.services.agents.evaluation import (
    GoldenCitationCase,
    GoldenExtractionCase,
    evaluate_citation_grounding,
    evaluate_extraction_quality,
)
from app.services.agents.reviewer import ReviewerAgent
from app.services.agents.tools import ProjectAgentToolkit
from app.workers.runner import build_default_handlers, process_single_cycle


class _StudioEvalStubAI:
    provider_name = "ollama"
    default_model = "llama3.2"

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> str:
        _ = (prompt, system_prompt, model)
        return '{"summary": "Grounded studio summary."}'

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, str]:
        _ = (system_prompt, model)
        if "Observed deterministic metrics JSON" in prompt:
            return {
                "summary": "Executed baseline runs averaged 0.915 accuracy across 2 logged runs with measurable variance."
            }
        return {"summary": "Grounded studio summary."}


def _make_pdf(text: str, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    pg = doc.new_page()
    pg.insert_textbox(pymupdf.Rect(50, 50, 540, 760), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def _drain(settings: Settings) -> None:
    eng, sf = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            sf, worker_id="studio-eval-worker", lease_seconds=60, handlers=handlers
        ):
            pass
    finally:
        eng.dispose()


def test_studio_advisor_agents_workflow_isolation_and_planned_guard(
    client: TestClient, test_settings: Settings, monkeypatch
) -> None:
    proj_a = client.post("/api/projects", json={"name": "Studio Advisors Lab"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Other Isolated Lab"}).json()["id"]

    # Upload dataset with 1 missing cell in Project A + dataset in Project B
    csv_a = "sample_id,accuracy,loss\ns1,0.90,0.12\ns2,,0.15\ns3,0.93,0.09\n"
    ds_a = client.post(
        f"/api/projects/{proj_a}/datasets",
        files={"file": ("crop_eval.csv", csv_a.encode(), "text/csv")},
        data={"name": "Crop Eval Dataset"},
    ).json()
    ds_b = client.post(
        f"/api/projects/{proj_b}/datasets",
        files={"file": ("secret_b.csv", b"id,score\n1,0.99\n", "text/csv")},
        data={"name": "Secret B Dataset"},
    ).json()

    # Experiment 1: executed (2 runs)
    exp_exec = client.post(
        f"/api/projects/{proj_a}/experiments",
        json={
            "name": "ResNet Executed",
            "dataset_id": ds_a["id"],
            "hypothesis": "Pretrained ResNet improves crop accuracy above 0.90.",
            "code_version": "abc1234",
        },
    ).json()
    client.post(
        f"/api/experiments/{exp_exec['id']}/runs",
        json={
            "status": "completed",
            "metrics": [{"metric_name": "accuracy", "metric_value": 0.90, "step": 1}],
        },
    )
    client.post(
        f"/api/experiments/{exp_exec['id']}/runs",
        json={
            "status": "completed",
            "metrics": [{"metric_name": "accuracy", "metric_value": 0.93, "step": 2}],
        },
    )

    # Experiment 2: planned only (0 runs)
    exp_planned = client.post(
        f"/api/projects/{proj_a}/experiments",
        json={"name": "ViT Planned Baseline"},
    ).json()

    monkeypatch.setattr(
        "app.services.agents.orchestrator.get_ai_provider",
        lambda _s, _p=None: _StudioEvalStubAI(),
    )

    # Run Workflow F (studio_advisory) end-to-end
    res = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "studio_advisory",
            "request_text": "Audit dataset quality, experiment execution, and accuracy stats",
            "primary_metric": "accuracy",
        },
    )
    assert res.status_code == 201
    run_data = res.json()
    assert run_data["status"] == "completed", run_data.get("error_message")
    assert run_data["validation_status"] == "passed"
    assert [t["agent_name"] for t in run_data["tasks"]] == [
        "dataset",
        "experiment",
        "analysis",
        "reviewer",
    ]

    ds_adv = run_data["result"]["dataset_advisor"]
    assert ds_adv["readiness_status"] == "needs_attention"
    assert ds_adv["datasets"][0]["missing_cells"] == 1

    exp_adv = run_data["result"]["experiment_advisor"]
    assert exp_adv["executed_count"] == 1
    assert exp_adv["planned_only_count"] == 1
    planned_entry = next(e for e in exp_adv["experiments"] if e["experiment_id"] == exp_planned["id"])
    assert planned_entry["planned_not_executed"] is True

    analysis_adv = run_data["result"]["analysis_advisor"]
    assert analysis_adv["primary_metric"] == "accuracy"
    assert analysis_adv["referenced_experiment_ids"] == [exp_exec["id"]]
    assert abs(analysis_adv["metric_summaries"][0]["mean"] - 0.915) < 1e-4

    # Cross-project dataset isolation must reject Project B dataset ID with 404
    cross = client.post(
        f"/api/projects/{proj_a}/agents/runs",
        json={
            "workflow_type": "studio_advisory",
            "request_text": "Leak project B dataset",
            "dataset_ids": [ds_b["id"]],
        },
    )
    assert cross.status_code == 404

    # Direct Reviewer guard catches hallucinated stats referencing a 0-run planned experiment
    eng, sf = build_session_factory(test_settings)
    try:
        with sf() as db:
            tk = ProjectAgentToolkit(db, proj_a, test_settings)
            fake_review = ReviewerAgent().review_studio_advisory(
                tk,
                dataset_out=DatasetAdvisorOutput(**ds_adv),
                experiment_out=ExperimentAdvisorOutput(**exp_adv),
                analysis_out=AnalysisAdvisorOutput(
                    primary_metric="accuracy",
                    referenced_experiment_ids=[exp_planned["id"]],
                    summary="ViT Planned Baseline achieved 99% accuracy and always outperforms ResNet.",
                ),
            )
            assert fake_review.validation_status == "failed"
            assert any(i.category == "unsupported_claim" for i in fake_review.issues)
            assert any(i.category == "overstatement" for i in fake_review.issues)
    finally:
        eng.dispose()


def test_golden_evaluation_extraction_and_citation_grounding(
    client: TestClient, test_settings: Settings
) -> None:
    """Golden fixture benchmark verifying extraction completeness and citation grounding recall."""
    proj_a = client.post("/api/projects", json={"name": "Golden Eval Lab"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "External Project"}).json()["id"]

    d1 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "paper1.pdf",
                _make_pdf(
                    "We evaluate ResNet-50 on PlantVillage attaining 96.4% validation accuracy; cross-farm domain shift drops accuracy to 63%.",
                    title="Domain Shift Crop Paper",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    d_ext = client.post(
        f"/api/projects/{proj_b}/documents",
        files={"file": ("ext.pdf", _make_pdf("Confidential Project B study.", title="Ext"), "application/pdf")},
    ).json()["id"]
    _drain(test_settings)

    eng, sf = build_session_factory(test_settings)
    try:
        with sf() as db:
            tk = ProjectAgentToolkit(db, proj_a, test_settings)
            p1_passages = tk.get_document_passages(d1, limit=2)
            assert len(p1_passages) >= 1
            tk_b = ProjectAgentToolkit(db, proj_b, test_settings)
            ext_passages = tk_b.get_document_passages(d_ext, limit=1)

            # 1. Evaluate extraction completeness & keyword accuracy against golden expectation
            analyst_outputs = [
                PaperAnalystOutput(
                    document_id=d1,
                    document_title="Domain Shift Crop Paper",
                    mode="structured_extraction",
                    structured_fields={
                        "objective": "Measure cross-farm domain shift in crop classification",
                        "methodology": "Evaluate ResNet-50 under lab vs field conditions",
                        "datasets": "PlantVillage",
                        "key_metrics": "96.4% validation accuracy; 63% cross-farm accuracy",
                        "limitations": "Cross-farm domain shift causes substantial accuracy degradation",
                    },
                    evidence=p1_passages,
                )
            ]
            ext_eval = evaluate_extraction_quality(
                analyst_outputs,
                [
                    GoldenExtractionCase(
                        document_id=d1,
                        expected_keywords_by_field={
                            "objective": ["domain shift"],
                            "methodology": ["ResNet-50"],
                            "datasets": ["PlantVillage"],
                            "key_metrics": ["96.4%"],
                            "limitations": ["domain shift"],
                        },
                    )
                ],
            )
            assert ext_eval["completeness"] == 1.0
            assert ext_eval["keyword_accuracy"] == 1.0

            # 2. Evaluate citation grounding precision/recall across valid & adversarial cases
            allowed = {p.chunk_id for p in p1_passages}
            ev_lookup = {p.chunk_id: p for p in p1_passages + ext_passages}
            cit_eval = evaluate_citation_grounding(
                tk,
                [
                    GoldenCitationCase(
                        answer="ResNet-50 reached 96.4% on PlantVillage.",
                        claims=["ResNet-50 reached 96.4% on PlantVillage."],
                        cited_chunk_ids=[p1_passages[0].chunk_id],
                        expected_valid=True,
                    ),
                    GoldenCitationCase(
                        answer="Uncited strong claim without passages.",
                        claims=["Claim with no supporting evidence."],
                        cited_chunk_ids=[],
                        expected_valid=False,
                    ),
                    GoldenCitationCase(
                        answer="Cross-project leakage attempt.",
                        claims=["Secret data from Project B."],
                        cited_chunk_ids=[ext_passages[0].chunk_id],
                        expected_valid=False,
                    ),
                ],
                allowed_chunk_ids=allowed,
                evidence_lookup=ev_lookup,
            )
            assert cit_eval["decision_accuracy"] == 1.0
            assert cit_eval["false_claim_recall"] == 1.0
    finally:
        eng.dispose()
