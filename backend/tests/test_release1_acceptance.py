from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import build_session_factory
from app.main import create_app
from app.services.ai.base import AIProvider, ProviderHealth
from app.workers.runner import build_default_handlers, process_single_cycle


class AcceptanceAIProvider(AIProvider):
    provider_name = "ollama"
    default_model = "acceptance-stub"

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="ollama",
            status="available",
            detail="Acceptance stub",
            default_model=self.default_model,
            available_models=[self.default_model],
        )

    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        return "Stub response"

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        return {
            "answer": "Verified evidence across the retrieved passages.",
            "direct_evidence": ["Observed retrieved metric and methodology details."],
            "interpretation": "Evidence aligns across selected papers.",
            "limitations": None,
            "cited_ids": ["P1", "P2"],
        }


def _make_text_heavy_pdf() -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": "Text Heavy Study", "author": "Dr. Ada Lovelace"})
    p1 = doc.new_page()
    p1.insert_text(
        (54, 72),
        "Abstract: Long-context retrieval requires preserving exact provenance across document pages.\n"
        + ("Empirical evaluation confirms deterministic indexing remains stable. " * 12),
    )
    p2 = doc.new_page()
    p2.insert_text(
        (54, 72),
        "Section 4: Experimental Findings.\n"
        "The exact phrase verified provenance benchmark appears on page two of this study.",
    )
    data = doc.tobytes()
    doc.close()
    return data


def _make_two_column_pdf() -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": "Two Column Layout Paper"})
    page = doc.new_page(width=612, height=792)
    left_lines = [
        "1. Introduction",
        "Left column discusses dense",
        "neural retrieval baselines",
        "for academic literature.",
    ]
    right_lines = [
        "2. Methodology",
        "Right column introduces",
        "two-column layout parsing",
        "without merging rows.",
    ]
    for idx, line in enumerate(left_lines):
        page.insert_text((54, 80 + idx * 16), line)
    for idx, line in enumerate(right_lines):
        page.insert_text((320, 80 + idx * 16), line)
    data = doc.tobytes()
    doc.close()
    return data


def _make_table_pdf() -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": "Tabular Benchmark Results"})
    page = doc.new_page()
    headers = ["Model", "Dataset", "F1 Score"]
    rows = [
        ["Baseline-Lexical", "SciFact", "0.742"],
        ["Hybrid-RRF", "SciFact", "0.819"],
    ]
    y = 80
    for col_idx, header in enumerate(headers):
        page.insert_text((60 + col_idx * 140, y), header)
    for row_idx, row in enumerate(rows, start=1):
        ry = y + row_idx * 24
        page.draw_rect(pymupdf.Rect(54, ry - 14, 480, ry + 6))
        for col_idx, cell in enumerate(row):
            page.insert_text((60 + col_idx * 140, ry), cell)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_image_pdf() -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": "Scanned Image Paper"})
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 120), False)
    pix.clear_with(200)
    page.insert_image(pymupdf.Rect(72, 72, 240, 240), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def _drain_worker(settings: Settings) -> int:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    ran_count = 0
    try:
        while process_single_cycle(
            session_factory,
            worker_id="acceptance-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            ran_count += 1
    finally:
        engine.dispose()
    return ran_count


def test_release1_pdf_format_matrix_and_acceptance_workflows(
    client, test_settings: Settings, monkeypatch
):
    # 1. Create two isolated projects
    proj_a = client.post(
        "/api/projects",
        json={"name": "Release 1 Primary", "research_objective": "Verify complete R1 matrix"},
    ).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Release 1 Isolated"}).json()["id"]

    # 2. Upload text-heavy, two-column, table, scanned, and corrupt PDFs
    doc_text = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("text_heavy.pdf", _make_text_heavy_pdf(), "application/pdf")},
    ).json()
    doc_cols = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("two_col.pdf", _make_two_column_pdf(), "application/pdf")},
    ).json()
    doc_table = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("table.pdf", _make_table_pdf(), "application/pdf")},
    ).json()
    doc_scan = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("scanned.pdf", _make_scanned_image_pdf(), "application/pdf")},
    ).json()
    doc_corrupt = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("corrupt.pdf", b"%PDF-1.5\nbroken-xref", "application/pdf")},
    ).json()

    # 3. Original PDFs are immediately accessible while jobs are still queued
    assert doc_text["extraction_status"] == "queued"
    assert client.get(f"/api/documents/{doc_text['id']}/file").status_code == 200

    # 4. Run background worker across all queued jobs
    ran = _drain_worker(test_settings)
    assert ran == 5

    # Verify text-heavy, two-column, and table documents reached 'ready'
    assert client.get(f"/api/documents/{doc_text['id']}").json()["extraction_status"] == "ready"
    assert client.get(f"/api/documents/{doc_cols['id']}").json()["extraction_status"] == "ready"
    assert client.get(f"/api/documents/{doc_table['id']}").json()["extraction_status"] == "ready"

    # Scanned PDF finishes 'ready' with honest non-OCR warning & empty page status, PDF still readable
    scan_detail = client.get(f"/api/documents/{doc_scan['id']}").json()
    assert scan_detail["extraction_status"] == "ready"
    assert any("OCR was not performed" in w for w in scan_detail["extraction_warnings"])
    scan_page = client.get(f"/api/documents/{doc_scan['id']}/pages/1").json()
    assert scan_page["extraction_status"] == "empty"
    assert client.get(f"/api/documents/{doc_scan['id']}/file").status_code == 200

    # Corrupt PDF failed extraction, appears in attention jobs, original still accessible, retry works
    corrupt_detail = client.get(f"/api/documents/{doc_corrupt['id']}").json()
    assert corrupt_detail["extraction_status"] == "failed"
    assert corrupt_detail["extraction_error"]
    assert client.get(f"/api/documents/{doc_corrupt['id']}/file").status_code == 200

    attention = client.get("/api/jobs?status=attention").json()
    assert any(item["id"] == doc_corrupt["latest_job"]["id"] for item in attention["items"])

    retry_res = client.post(f"/api/jobs/{doc_corrupt['latest_job']['id']}/retry")
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"

    # 5. Exact phrase search across two-column, table, and text-heavy papers -> opens exact page
    phrase_hit = client.get(
        f'/api/projects/{proj_a}/search?q="verified provenance benchmark"'
    ).json()
    assert phrase_hit["total"] == 1
    assert phrase_hit["items"][0]["document_id"] == doc_text["id"]
    assert phrase_hit["items"][0]["page_number"] == 2
    assert (
        client.get(f"/api/documents/{doc_text['id']}/pages/2").json()["page_number"] == 2
    )

    col_hit = client.get(f'/api/projects/{proj_a}/search?q="two-column layout parsing"').json()
    assert col_hit["total"] == 1
    assert col_hit["items"][0]["document_id"] == doc_cols["id"]

    table_hit = client.get(f"/api/projects/{proj_a}/search?q=0.819").json()
    assert table_hit["total"] == 1
    assert table_hit["items"][0]["document_id"] == doc_table["id"]

    # Empty search results handled cleanly
    assert client.get(f"/api/projects/{proj_a}/search?q=nonexistenttermxyz").json()["total"] == 0
    assert client.get(f"/api/documents/{doc_text['id']}/search?q=nonexistenttermxyz").json()["total_matches"] == 0

    # 6. Notes & highlights persistence
    hl = client.post(
        f"/api/documents/{doc_text['id']}/highlights",
        json={"page_index": 1, "selected_text": "verified provenance benchmark", "color": "green"},
    )
    assert hl.status_code == 201
    note = client.post(
        f"/api/documents/{doc_text['id']}/notes",
        json={"title": "Benchmark note", "content": "Found on page 2", "page_index": 1},
    )
    assert note.status_code == 201

    # 7. Single-paper & Multi-paper AI Q&A with evidence citations
    monkeypatch.setattr(
        "app.services.intelligence.get_ai_provider",
        lambda _s, _p=None: AcceptanceAIProvider(),
    )
    single_conv = client.post(
        f"/api/projects/{proj_a}/conversations",
        json={"mode": "single_paper", "document_ids": [doc_text["id"]]},
    ).json()["id"]
    single_qa = client.post(
        f"/api/conversations/{single_conv}/messages",
        json={"content": "What does the verified provenance benchmark show?"},
    )
    assert single_qa.status_code == 200
    assert len(single_qa.json()["assistant_message"]["citations"]) >= 1

    multi_conv = client.post(
        f"/api/projects/{proj_a}/conversations",
        json={"mode": "all_papers", "document_ids": []},
    ).json()["id"]
    multi_qa = client.post(
        f"/api/conversations/{multi_conv}/messages",
        json={"content": "Compare retrieval baselines and Hybrid-RRF F1 score."},
    )
    assert multi_qa.status_code == 200
    assert len(multi_qa.json()["assistant_message"]["citations"]) >= 1

    # 8. Restart application and verify complete persistence + zero leakage to Project B
    restarted_app = create_app(test_settings)
    with TestClient(restarted_app) as client2:
        assert client2.get(f"/api/projects/{proj_a}").status_code == 200
        assert client2.get(f"/api/projects/{proj_a}/documents").json()["total"] == 5
        assert client2.get(f"/api/documents/{doc_text['id']}/pages/2").status_code == 200
        assert client2.get(f"/api/documents/{doc_text['id']}/highlights").json()["total"] == 1
        assert client2.get(f"/api/documents/{doc_text['id']}/notes").json()["total"] == 1
        assert len(client2.get(f"/api/conversations/{multi_conv}").json()["messages"]) == 2

        # Project B isolation check
        assert client2.get(f"/api/projects/{proj_b}/documents").json()["total"] == 0
        assert client2.get(f'/api/projects/{proj_b}/search?q="verified provenance benchmark"').json()["total"] == 0
        assert client2.get(f"/api/projects/{proj_b}/notes").json()["total"] == 0
        assert client2.get(f"/api/projects/{proj_b}/conversations").json()["total"] == 0
