import pymupdf

from app.core.config import Settings
from app.db.session import build_session_factory
from app.workers.runner import build_default_handlers, process_single_cycle


def _make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_reader_page_lookup_and_in_document_search(client, test_settings: Settings):
    project_id = client.post("/api/projects", json={"name": "Reader Test"}).json()["id"]
    pdf_bytes = _make_pdf(
        [
            "Introduction to neural scaling laws and compute-optimal training.",
            "Methodology: we evaluate sparse autoencoders on residual stream activations.",
            "Conclusion: sparse autoencoders isolate monosemantic features cleanly.",
        ]
    )
    doc_id = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("scaling.pdf", pdf_bytes, "application/pdf")},
    ).json()["id"]

    engine, session_factory = build_session_factory(test_settings)
    try:
        process_single_cycle(
            session_factory,
            worker_id="reader-worker",
            lease_seconds=60,
            handlers=build_default_handlers(test_settings),
        )
    finally:
        engine.dispose()

    # Single page endpoint (1-based URL -> 0-based page_index)
    p2 = client.get(f"/api/documents/{doc_id}/pages/2")
    assert p2.status_code == 200
    assert p2.json()["page_index"] == 1
    assert p2.json()["page_number"] == 2
    assert "sparse autoencoders" in p2.json()["extracted_text"]

    # Out of range page
    assert client.get(f"/api/documents/{doc_id}/pages/0").status_code == 404
    assert client.get(f"/api/documents/{doc_id}/pages/99").status_code == 404

    # In-document search
    search_res = client.get(f"/api/documents/{doc_id}/search?q=sparse+autoencoders")
    assert search_res.status_code == 200
    payload = search_res.json()
    assert payload["total_matches"] == 2
    assert [m["page_number"] for m in payload["matches"]] == [2, 3]
    assert payload["matches"][0]["page_index"] == 1


def test_notes_and_highlights_crud_and_persistence(client):
    project_id = client.post("/api/projects", json={"name": "Annotations Project"}).json()["id"]
    pdf_bytes = _make_pdf(["Page one sample sentence about causal interventions."])
    doc_id = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("causal.pdf", pdf_bytes, "application/pdf")},
    ).json()["id"]

    # Create highlight
    hl_res = client.post(
        f"/api/documents/{doc_id}/highlights",
        json={
            "page_index": 0,
            "selected_text": "causal interventions",
            "start_offset": 31,
            "end_offset": 51,
            "color": "amber",
            "note": "Key method phrase",
        },
    )
    assert hl_res.status_code == 201
    hl_id = hl_res.json()["id"]

    # List highlights
    hls = client.get(f"/api/documents/{doc_id}/highlights").json()
    assert hls["total"] == 1
    assert hls["items"][0]["selected_text"] == "causal interventions"

    # Update & delete highlight
    hl_patch = client.patch(f"/api/highlights/{hl_id}", json={"color": "blue", "note": "Updated"})
    assert hl_patch.status_code == 200
    assert hl_patch.json()["color"] == "blue"

    # Create document note
    note_res = client.post(
        f"/api/documents/{doc_id}/notes",
        json={"title": "Method takeaway", "content": "Uses causal patching.", "page_index": 0},
    )
    assert note_res.status_code == 201
    note_id = note_res.json()["id"]

    # Appears in both document notes and project notes
    assert client.get(f"/api/documents/{doc_id}/notes").json()["total"] == 1
    assert client.get(f"/api/projects/{project_id}/notes").json()["total"] == 1

    # Update & delete note + highlight
    assert client.patch(f"/api/notes/{note_id}", json={"content": "Verified patching."}).status_code == 200
    assert client.delete(f"/api/notes/{note_id}").status_code == 204
    assert client.delete(f"/api/highlights/{hl_id}").status_code == 204
    assert client.get(f"/api/documents/{doc_id}/highlights").json()["total"] == 0
