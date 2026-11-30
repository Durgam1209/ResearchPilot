from typing import Any

import pymupdf

from app.core.config import Settings
from app.db.session import build_session_factory
from app.main import create_app
from app.services.ai.base import AIProvider, ProviderHealth
from app.workers.runner import build_default_handlers, process_single_cycle
from fastapi.testclient import TestClient


class StubAIProvider(AIProvider):
    provider_name = "ollama"
    default_model = "stub-llama3.2"

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[str] = []

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="ollama",
            status="available",
            detail="Stub provider",
            default_model=self.default_model,
            available_models=[self.default_model],
        )

    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        self.calls.append(prompt)
        return str(self.payload)

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append(prompt)
        return self.payload


def _make_pdf(pages: list[str], *, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _drain(settings: Settings) -> None:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            session_factory,
            worker_id="ai-test-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            pass
    finally:
        engine.dispose()


def test_grounded_qa_citation_validation_and_persistence(client, test_settings: Settings, monkeypatch):
    proj_a = client.post("/api/projects", json={"name": "Interpretability"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Other Project"}).json()["id"]

    doc1_id = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "paper1.pdf",
                _make_pdf(
                    [
                        "Abstract: sparse autoencoders decompose polysemantic neuron activations.",
                        "Section 2: L1 sparsity penalty of 0.05 yields 82% monosemantic features.",
                    ],
                    title="SAE Foundations",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    doc2_id = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "paper2.pdf",
                _make_pdf(
                    [
                        "TopK sparse autoencoders avoid dead latents without L1 shrinkage.",
                    ],
                    title="TopK Autoencoders",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    client.post(
        f"/api/projects/{proj_b}/documents",
        files={
            "file": (
                "secret.pdf",
                _make_pdf(["Secret project B sparse autoencoders note."], title="Secret B"),
                "application/pdf",
            )
        },
    )
    _drain(test_settings)

    # Create multi-paper conversation
    conv = client.post(
        f"/api/projects/{proj_a}/conversations",
        json={"mode": "selected_papers", "document_ids": [doc1_id, doc2_id]},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    # Stub returns P1 (valid), P99 (fabricated), and fake UUID (fabricated)
    stub = StubAIProvider(
        {
            "answer": "Sparse autoencoders decompose activations using L1 or TopK sparsity.",
            "direct_evidence": ["L1 sparsity penalty of 0.05 yields 82% monosemantic features."],
            "interpretation": "Both papers target monosemantic feature extraction.",
            "limitations": None,
            "cited_ids": ["P1", "P99", "00000000-0000-0000-0000-000000000000"],
        }
    )
    monkeypatch.setattr("app.services.intelligence.get_ai_provider", lambda _s, _p=None: stub)

    ask_res = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "How do sparse autoencoders extract monosemantic features?"},
    )
    assert ask_res.status_code == 200
    assistant_msg = ask_res.json()["assistant_message"]
    assert assistant_msg["structured"]["status"] == "grounded"
    # Only the single valid citation (P1) survives validation; fabricated IDs are stripped
    assert len(assistant_msg["citations"]) == 1
    assert assistant_msg["citations"][0]["document_id"] in {doc1_id, doc2_id}
    assert assistant_msg["citations"][0]["page_number"] >= 1

    # Insufficient evidence query should NOT invoke AI provider
    calls_before = len(stub.calls)
    no_ev = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "What does this say about quantum chromodynamics lattices?"},
    )
    assert no_ev.status_code == 200
    assert len(stub.calls) == calls_before
    assert no_ev.json()["assistant_message"]["structured"]["status"] == "insufficient_evidence"
    assert no_ev.json()["assistant_message"]["citations"] == []

    # Verify persistence across app restart
    app_restarted = create_app(test_settings)
    with TestClient(app_restarted) as restarted_client:
        detail = restarted_client.get(f"/api/conversations/{conv_id}")
        assert detail.status_code == 200
        assert len(detail.json()["messages"]) == 4


def test_paper_summary_and_provider_unavailable_handling(client, test_settings: Settings, monkeypatch):
    proj_id = client.post("/api/projects", json={"name": "Summary Project"}).json()["id"]
    doc_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={
            "file": (
                "summary.pdf",
                _make_pdf(
                    [
                        "We propose a benchmark for causal circuit faithfulness.",
                        "Our evaluation measures recovery across 12 transformer layers.",
                    ],
                    title="Circuit Faithfulness Benchmark",
                ),
                "application/pdf",
            )
        },
    ).json()["id"]
    _drain(test_settings)

    stub = StubAIProvider(
        {
            "overview": "Introduces a benchmark for causal circuit faithfulness.",
            "key_findings": ["Measures recovery across 12 transformer layers."],
            "methodology": "Evaluates causal patching across layers.",
            "limitations": "Limited to 12-layer models.",
            "cited_ids": ["P1", "P2"],
        }
    )
    monkeypatch.setattr("app.services.intelligence.get_ai_provider", lambda _s, _p=None: stub)

    sum_res = client.post(f"/api/documents/{doc_id}/summarize", json={})
    assert sum_res.status_code == 200
    summary = sum_res.json()
    assert summary["document_id"] == doc_id
    assert len(summary["citations"]) == 2
    assert summary["citations"][0]["page_number"] == 1

    # Unreachable Ollama endpoint returns explicit 503 ai_provider_unavailable
    monkeypatch.undo()
    test_settings.ollama_url = "http://127.0.0.1:19999"
    conv_id = client.post(
        f"/api/projects/{proj_id}/conversations",
        json={"mode": "single_paper", "document_ids": [doc_id]},
    ).json()["id"]
    fail_res = client.post(
        f"/api/conversations/{conv_id}/messages",
        json={"content": "What benchmark does this paper propose?"},
    )
    assert fail_res.status_code == 503
    assert fail_res.json()["error"]["code"] == "ai_provider_unavailable"
