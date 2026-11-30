import pymupdf
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import build_session_factory
from app.models.document import DocumentChunk, DocumentPage
from app.workers.runner import build_default_handlers, process_single_cycle


def _make_pdf_bytes(pages: list[str], *, title: str = "", author: str = "") -> bytes:
    doc = pymupdf.open()
    if title or author:
        doc.set_metadata({"title": title, "author": author})
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_upload_immediate_file_access_and_background_extraction(client, test_settings: Settings):
    project_id = client.post("/api/projects", json={"name": "Literature Test"}).json()["id"]

    pdf_bytes = _make_pdf_bytes(
        [
            "Page one discusses sparse autoencoders and mechanistic interpretability in detail.",
            "Page two evaluates causal feature steering across residual stream layers.",
        ],
        title="Sparse Autoencoder Circuits",
        author="Alice Researcher; Bob Scientist",
    )

    upload_res = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("sae_circuits.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_res.status_code == 201
    doc = upload_res.json()
    assert doc["extraction_status"] == "queued"
    assert doc["original_filename"] == "sae_circuits.pdf"
    assert doc["latest_job"]["status"] == "queued"
    doc_id = doc["id"]
    job_id = doc["latest_job"]["id"]

    # Original file is immediately accessible before worker finishes extraction
    file_res = client.get(f"/api/documents/{doc_id}/file")
    assert file_res.status_code == 200
    assert file_res.headers["content-type"] == "application/pdf"
    assert file_res.content == pdf_bytes

    # Run background worker cycle
    engine, session_factory = build_session_factory(test_settings)
    try:
        ran = process_single_cycle(
            session_factory,
            worker_id="test-worker",
            lease_seconds=60,
            handlers=build_default_handlers(test_settings),
        )
        assert ran is True

        with session_factory() as db:
            chunks = list(
                db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id))
            )
            assert len(chunks) == 2
            pages = list(
                db.scalars(
                    select(DocumentPage)
                    .where(DocumentPage.document_id == doc_id)
                    .order_by(DocumentPage.page_index)
                )
            )
            assert [p.page_index for p in pages] == [0, 1]
    finally:
        engine.dispose()

    # Check updated document & pages via API
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["extraction_status"] == "ready"
    assert detail["title"] == "Sparse Autoencoder Circuits"
    assert detail["authors"] == ["Alice Researcher", "Bob Scientist"]
    assert detail["page_count"] == 2
    assert detail["latest_job"]["status"] == "completed"

    pages_res = client.get(f"/api/documents/{doc_id}/pages")
    assert pages_res.status_code == 200
    pages_data = pages_res.json()
    assert pages_data["page_count"] == 2
    assert pages_data["pages"][0]["page_index"] == 0
    assert pages_data["pages"][0]["page_number"] == 1
    assert "sparse autoencoders" in pages_data["pages"][0]["extracted_text"]

    job_res = client.get(f"/api/jobs/{job_id}").json()
    assert job_res["status"] == "completed"


def test_duplicate_detection_and_override(client):
    project_a = client.post("/api/projects", json={"name": "Project A"}).json()["id"]
    project_b = client.post("/api/projects", json={"name": "Project B"}).json()["id"]
    pdf_bytes = _make_pdf_bytes(["Identical paper body text for SHA256 deduplication testing."])

    first = client.post(
        f"/api/projects/{project_a}/documents",
        files={"file": ("paper.pdf", pdf_bytes, "application/pdf")},
    )
    assert first.status_code == 201

    # Same project duplicate rejected with 409 + existing document details
    dup = client.post(
        f"/api/projects/{project_a}/documents",
        files={"file": ("paper_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "duplicate_document"
    assert dup.json()["error"]["details"]["existing_document"]["id"] == first.json()["id"]

    # Explicit override allowed
    allowed = client.post(
        f"/api/projects/{project_a}/documents",
        data={"allow_duplicate": "true"},
        files={"file": ("paper_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert allowed.status_code == 201

    # Project isolation: same file in another project is not a duplicate
    other_proj = client.post(
        f"/api/projects/{project_b}/documents",
        files={"file": ("paper.pdf", pdf_bytes, "application/pdf")},
    )
    assert other_proj.status_code == 201


def test_invalid_upload_and_corrupt_pdf_retry(client, test_settings: Settings):
    project_id = client.post("/api/projects", json={"name": "Error Handling"}).json()["id"]

    # Non-PDF rejected
    bad_ext = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["error"]["code"] == "invalid_file_type"

    # Fake .pdf extension without %PDF- header rejected
    bad_magic = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
    )
    assert bad_magic.status_code == 400
    assert bad_magic.json()["error"]["code"] == "invalid_pdf_header"

    # Corrupt PDF passes header check but fails PyMuPDF extraction, retaining original file
    corrupt_bytes = b"%PDF-1.4\n%corrupted-body-without-xref-or-pages"
    corrupt_res = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("corrupt.pdf", corrupt_bytes, "application/pdf")},
    )
    assert corrupt_res.status_code == 201
    doc_id = corrupt_res.json()["id"]
    job_id = corrupt_res.json()["latest_job"]["id"]

    engine, session_factory = build_session_factory(test_settings)
    try:
        process_single_cycle(
            session_factory,
            worker_id="test-worker",
            lease_seconds=60,
            handlers=build_default_handlers(test_settings),
        )
    finally:
        engine.dispose()

    failed_detail = client.get(f"/api/documents/{doc_id}").json()
    assert failed_detail["extraction_status"] == "failed"
    assert failed_detail["extraction_error"]
    # Original file remains downloadable even when extraction fails
    assert client.get(f"/api/documents/{doc_id}/file").status_code == 200

    # Retry transitions back to queued
    retry_res = client.post(f"/api/jobs/{job_id}/retry")
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"
    assert retry_res.json()["attempts"] == 0
    assert client.get(f"/api/documents/{doc_id}").json()["extraction_status"] == "queued"


def test_metadata_update_and_delete(client, test_settings: Settings):
    project_id = client.post("/api/projects", json={"name": "Metadata Project"}).json()["id"]
    pdf_bytes = _make_pdf_bytes(["Sample paper text for update and delete tests."])
    doc_id = client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
    ).json()["id"]

    patch_res = client.patch(
        f"/api/documents/{doc_id}",
        json={
            "title": "Edited Paper Title",
            "authors": ["Jane Doe"],
            "publication_year": 2025,
            "reading_status": "reading",
            "tags": ["interpretability", "benchmarks"],
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["title"] == "Edited Paper Title"
    assert updated["reading_status"] == "reading"
    assert updated["tags"] == ["interpretability", "benchmarks"]

    del_res = client.delete(f"/api/documents/{doc_id}")
    assert del_res.status_code == 204
    assert client.get(f"/api/documents/{doc_id}").status_code == 404
    stored_path = test_settings.resolved_data_dir / "documents" / doc_id / "original.pdf"
    assert not stored_path.exists()


def test_upload_succeeds_during_concurrent_slow_embedding_indexing(client, test_settings: Settings):
    """Ensure index_document_embeddings does not hold SQLite write locks during network embed I/O."""
    import threading
    import time

    from app.services.indexing import index_document_embeddings

    proj_id = client.post("/api/projects", json={"name": "Concurrent Upload Lab"}).json()["id"]
    doc1_id = client.post(
        f"/api/projects/{proj_id}/documents",
        files={"file": ("doc1.pdf", _make_pdf_bytes(["First paper content for embedding."]), "application/pdf")},
    ).json()["id"]

    engine, sf = build_session_factory(test_settings)
    handlers = build_default_handlers(test_settings)
    try:
        while process_single_cycle(sf, worker_id="conc-worker", lease_seconds=60, handlers=handlers):
            pass

        started = threading.Event()
        errors: list[Exception] = []

        class _SlowEmbed:
            default_embed_model = "nomic-embed-text"

            def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
                _ = model
                started.set()
                time.sleep(0.4)
                return [[0.5, 0.5] for _ in texts]

        def _bg_embed() -> None:
            try:
                with sf() as bg_db:
                    index_document_embeddings(bg_db, test_settings, doc1_id, commit=True, provider_override=_SlowEmbed())
            except Exception as exc:  # pragma: no cover - assertion verifies empty
                errors.append(exc)

        t = threading.Thread(target=_bg_embed)
        t.start()
        assert started.wait(timeout=3.0)

        # Uploading doc2 & doc3 while slow network embedding runs must NOT fail with database is locked
        for idx in (2, 3):
            res = client.post(
                f"/api/projects/{proj_id}/documents",
                files={"file": (f"doc{idx}.pdf", _make_pdf_bytes([f"Concurrent upload #{idx}"]), "application/pdf")},
            )
            assert res.status_code == 201, res.text
        t.join(timeout=5.0)
        assert not errors
    finally:
        engine.dispose()
