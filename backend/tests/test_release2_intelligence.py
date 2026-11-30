from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import build_session_factory
from app.main import create_app
from app.services.ai.base import AIProvider, ProviderHealth
from app.workers.runner import build_default_handlers, process_single_cycle


class Release2StubProvider(AIProvider):
    provider_name = "ollama"
    default_model = "r2-stub"

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="ollama",
            status="available",
            detail="Stub",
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
        idx = min(self.calls, len(self.responses) - 1)
        self.calls += 1
        return self.responses[idx]


def _make_pdf(pages: list[str], *, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    for text in pages:
        page = doc.new_page()
        page.insert_text((60, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _drain(settings: Settings) -> None:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            session_factory,
            worker_id="r2-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            pass
    finally:
        engine.dispose()


def test_structured_paper_analysis_unknown_and_citation_enforcement(
    client, test_settings: Settings, monkeypatch
):
    proj_id = client.post("/api/projects", json={"name": "R2 Analysis"}).json()["id"]
    doc_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "method.pdf",
                _make_pdf(
                    [
                        "Objective: evaluate dense retrieval on SciFact.",
                        "Results: F1 reached 0.84 on SciFact. Limitations: English only.",
                    ],
                    title="Dense Retrieval Eval",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)

    stub = Release2StubProvider(
        [
            {
                "objective": {"value": "Evaluate dense retrieval on SciFact.", "cited_ids": ["P1"]},
                "methodology": {"value": "Invented methodology without valid citation.", "cited_ids": ["P99"]},
                "dataset": {"value": "SciFact", "cited_ids": ["P1"]},
                "model": {"value": "Not identified", "cited_ids": ["P1"]},
                "metrics": {"value": "F1", "cited_ids": ["P2"]},
                "results": {"value": "0.84 F1 on SciFact", "cited_ids": ["P2"]},
                "limitations": {"value": "English only", "cited_ids": ["P2"]},
                "future_work": {"value": None, "cited_ids": []},
            }
        ]
    )
    monkeypatch.setattr("app.services.release2.get_ai_provider", lambda _s, _p=None: stub)

    res = client.post(f"/api/documents/{doc_id}/analyze", json={})
    assert res.status_code == 200
    fields = {f["field"]: f for f in res.json()["fields"]}
    assert fields["objective"]["status"] == "identified"
    assert fields["objective"]["citations"][0]["page_number"] == 1
    # Unsupported/fabricated citation forces field to 'not_identified'
    assert fields["methodology"]["status"] == "not_identified"
    assert fields["methodology"]["value"] is None
    # Explicit "Not identified" remains 'not_identified'
    assert fields["model"]["status"] == "not_identified"
    assert fields["results"]["citations"][0]["page_number"] == 2

    # Cached GET works without calling model again
    cached = client.get(f"/api/documents/{doc_id}/analysis")
    assert cached.status_code == 200
    assert stub.calls == 1


def test_paper_comparison_contradictions_and_gap_promotion(
    client, test_settings: Settings, monkeypatch
):
    proj_id = client.post("/api/projects", json={"name": "R2 Comparison & Gaps"}).json()["id"]
    d1 = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "p1.pdf",
                _make_pdf(["Paper 1: L1 sparsity outperforms TopK on small models."], title="Paper One"),
                "application/pdf",
            )
        },
    ).json()["id"]
    d2 = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "p2.pdf",
                _make_pdf(["Paper 2: TopK outperforms L1 sparsity and avoids shrinkage."], title="Paper Two"),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)

    stub = Release2StubProvider(
        [
            {
                "objective": {"value": "Compare L1 vs TopK", "cited_ids": ["P1"]},
                "methodology": {"value": "L1 penalty", "cited_ids": ["P1"]},
                "dataset": {"value": None, "cited_ids": []},
                "model": {"value": "Small MLP", "cited_ids": ["P1"]},
                "metrics": {"value": "Reconstruction loss", "cited_ids": ["P1"]},
                "results": {"value": "L1 beats TopK", "cited_ids": ["P1"]},
                "limitations": {"value": "Small scale", "cited_ids": ["P1"]},
                "future_work": {"value": None, "cited_ids": []},
            },
            {
                "objective": {"value": "Avoid L1 shrinkage", "cited_ids": ["P1"]},
                "methodology": {"value": "TopK activation", "cited_ids": ["P1"]},
                "dataset": {"value": None, "cited_ids": []},
                "model": {"value": "Transformer", "cited_ids": ["P1"]},
                "metrics": {"value": "Dead latents", "cited_ids": ["P1"]},
                "results": {"value": "TopK beats L1", "cited_ids": ["P1"]},
                "limitations": {"value": "Hyperparameter k tuning", "cited_ids": ["P1"]},
                "future_work": {"value": None, "cited_ids": []},
            },
            {
                "contradictions": [
                    {
                        "title": "L1 vs TopK performance disagreement",
                        "description": "Paper One reports L1 outperforms TopK while Paper Two reports TopK outperforms L1.",
                        "rationale": "Model scale and architecture differ.",
                        "cited_ids": ["P1", "P2"],
                    },
                    {
                        "title": "Invalid single-paper contradiction",
                        "description": "Should be filtered out because only one paper cited.",
                        "rationale": "Single source",
                        "cited_ids": ["P1"],
                    },
                ],
                "gaps": [
                    {
                        "title": "Cross-scale L1 vs TopK benchmark gap",
                        "description": "Neither study tests L1 vs TopK on matched architectures.",
                        "rationale": "Stated scale differences.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
                "research_questions": [
                    {
                        "title": "Does architecture scale determine whether TopK outperforms L1?",
                        "description": "Controlled comparison across MLP and Transformer.",
                        "rationale": "Resolves apparent contradiction.",
                        "cited_ids": ["P1", "P2"],
                    }
                ],
                "hypotheses": [],
            },
        ]
    )
    monkeypatch.setattr("app.services.release2.get_ai_provider", lambda _s, _p=None: stub)

    comp = client.post(
        f"/api/projects/{proj_id}/compare",
        json={"document_ids": [d1, d2], "title": "L1 vs TopK Matrix"},
    )
    assert comp.status_code == 201
    comp_data = comp.json()
    assert comp_data["title"] == "L1 vs TopK Matrix"
    results_row = next(r for r in comp_data["dimensions"] if r["dimension"] == "results")
    assert results_row["cells"][0]["value"] == "L1 beats TopK"
    assert results_row["cells"][1]["value"] == "TopK beats L1"

    # Discover contradictions & gaps
    disc = client.post(
        f"/api/projects/{proj_id}/insights/discover",
        json={"document_ids": [d1, d2]},
    )
    assert disc.status_code == 201
    items = disc.json()["items"]
    # Single-paper contradiction was filtered out; 1 contradiction + 1 gap + 1 question remain
    assert len(items) == 3
    contradictions = [i for i in items if i["kind"] == "contradiction"]
    assert len(contradictions) == 1
    assert len(contradictions[0]["document_ids"]) == 2

    rq = next(i for i in items if i["kind"] == "research_question")
    # Promote accepted research question to project research_questions
    promoted = client.post(f"/api/insights/{rq['id']}/promote-question")
    assert promoted.status_code == 200
    assert rq["title"] in promoted.json()["research_questions"]

    # Reject gap candidate
    gap = next(i for i in items if i["kind"] == "gap")
    upd = client.patch(
        f"/api/insights/{gap['id']}",
        json={"status": "rejected", "reviewer_note": "Out of scope"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "rejected"

    # Verify persistence across restart
    app2 = create_app(test_settings)
    with TestClient(app2) as c2:
        assert c2.get(f"/api/projects/{proj_id}/comparisons").json()["total"] == 1
        assert c2.get(f"/api/projects/{proj_id}/insights").json()["total"] == 3


def test_extract_json_object_repairs_missing_and_trailing_commas() -> None:
    from app.services.ai.ollama import extract_json_object

    malformed = """```json
    {
      "gaps": [
        {
          "title": "Field gap"
          "description": "Missing comma after title",
          "cited_ids": ["P1",],
        }
        {
          "title": "Second gap",
          "description": "Missing comma between array items",
          "cited_ids": ["P2"]
        },
      ]
    }
    ```"""
    parsed = extract_json_object(malformed)
    assert len(parsed["gaps"]) == 2
    assert parsed["gaps"][0]["cited_ids"] == ["P1"]
