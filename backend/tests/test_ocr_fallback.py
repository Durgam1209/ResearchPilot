import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import build_session_factory
from app.main import create_app
from app.workers.runner import build_default_handlers, process_single_cycle


def _make_real_image_scanned_pdf(text: str) -> bytes:
    """Create a PDF whose page contains ONLY a raster PNG image (no selectable text layer)."""
    src = pymupdf.open()
    src_page = src.new_page(width=612, height=792)
    src_page.insert_text((60, 120), text, fontsize=22)
    pix = src_page.get_pixmap(dpi=180)
    png_bytes = pix.tobytes("png")
    src.close()

    scanned = pymupdf.open()
    pg = scanned.new_page(width=612, height=792)
    pg.insert_image(pymupdf.Rect(0, 0, 612, 792), stream=png_bytes)
    out = scanned.tobytes()
    scanned.close()
    return out


def _drain(settings: Settings) -> int:
    eng, sf = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    count = 0
    try:
        while process_single_cycle(sf, worker_id="ocr-test-worker", lease_seconds=60, handlers=handlers):
            count += 1
    finally:
        eng.dispose()
    return count


def test_scanned_pdf_manual_and_auto_ocr_worker_fallback(client: TestClient, test_settings: Settings) -> None:
    proj_id = client.post("/api/projects", json={"name": "OCR Scanned Paper Lab"}).json()["id"]
    scanned_bytes = _make_real_image_scanned_pdf("PlantVillage Scanned Study Accuracy 94.5")

    # 1. Manual OCR endpoint test: upload -> extract_pdf marks ready with empty scanned page -> POST /ocr
    up = client.post(
        f"/api/projects/{proj_id}/documents",
        files={"file": ("scanned_study.pdf", scanned_bytes, "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # First worker cycle extracts PDF cleanly (test_settings.environment == "test" skips auto-OCR)
    assert _drain(test_settings) == 1
    pre_detail = client.get(f"/api/documents/{doc_id}").json()
    assert pre_detail["extraction_status"] == "ready"
    assert client.get(f"/api/documents/{doc_id}/file").status_code == 200
    assert client.get(f"/api/documents/{doc_id}/pages/1").json()["extraction_status"] == "empty"
    assert client.get(f"/api/projects/{proj_id}/search?q=PlantVillage").json()["total"] == 0

    # Queue OCR via API endpoint and drain worker using rapidocr-onnxruntime
    ocr_res = client.post(f"/api/documents/{doc_id}/ocr")
    assert ocr_res.status_code == 202
    assert ocr_res.json()["job_type"] == "ocr_pdf"
    assert _drain(test_settings) == 1

    post_detail = client.get(f"/api/documents/{doc_id}").json()
    assert any("OCR completed on page(s) [1]" in w for w in post_detail["extraction_warnings"])
    page1 = client.get(f"/api/documents/{doc_id}/pages/1").json()
    assert page1["extraction_status"] == "success"
    assert "plantvillage" in page1["extracted_text"].lower()
    assert page1["extraction_metadata"]["ocr_performed"] is True

    # Scanned page is now searchable via FTS5
    search_hits = client.get(f"/api/projects/{proj_id}/search?q=PlantVillage").json()
    assert search_hits["total"] == 1
    assert search_hits["items"][0]["page_number"] == 1

    # 2. Automatic worker-queued OCR fallback when environment != "test"
    dev_settings = test_settings.model_copy(update={"environment": "development", "ocr_auto_enqueue": True})
    with TestClient(create_app(dev_settings)) as dev_client:
        up2 = dev_client.post(
            f"/api/projects/{proj_id}/documents",
            files={"file": ("auto_scanned.pdf", _make_real_image_scanned_pdf("Foliar Blight Auto OCR 88"), "application/pdf")},
        )
        assert up2.status_code == 201
        doc2_id = up2.json()["id"]
        # Both extract_pdf + auto-queued ocr_pdf run sequentially in worker drain
        ran = _drain(dev_settings)
        assert ran == 2
        auto_page = dev_client.get(f"/api/documents/{doc2_id}/pages/1").json()
        assert auto_page["extraction_status"] == "success"
        assert "foliar" in auto_page["extracted_text"].lower()

    # 3. Disabled OCR returns explicit 409 diagnostic
    assert client.post("/api/documents/nonexistent-id/ocr").status_code == 404
    disabled_settings = test_settings.model_copy(update={"ocr_enabled": False})
    with TestClient(create_app(disabled_settings)) as dis_client:
        dis_res = dis_client.post(f"/api/documents/{doc_id}/ocr")
        assert dis_res.status_code == 409
        assert dis_res.json()["error"]["code"] == "ocr_unavailable"
