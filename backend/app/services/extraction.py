import logging
import re
import unicodedata

import pymupdf
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.document import Document, DocumentChunk, DocumentPage
from app.models.job import ProcessingJob
from app.schemas.document import ProcessingJobResponse
from app.services.indexing import index_document_chunks, index_document_embeddings, remove_document_from_index
from app.services.ocr import is_ocr_available, ocr_pdf_page
from app.services.storage import resolve_document_path
from app.workers.queue import enqueue_job

logger = logging.getLogger("researchpilot.extraction")

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 160
LOW_TEXT_CHAR_THRESHOLD = 20
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_LATEXIT_XML_RE = re.compile(r"<latexit\b[^>]*>.*?</latexit>", re.IGNORECASE | re.DOTALL)


def _clean_extracted_pdf_text(raw_text: str) -> str:
    """Normalize ligatures (ﬁ->fi) and strip embedded LaTeXiT XML base64 artifacts."""
    cleaned = raw_text.replace("\x00", "")
    cleaned = _LATEXIT_XML_RE.sub(" ", cleaned)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    return cleaned.strip()


def _parse_authors(raw_author: str | None) -> list[str]:
    if not raw_author or not raw_author.strip():
        return []
    parts = re.split(r"[;\n]|,\s*(?=[A-Z])", raw_author.strip())
    return [part.strip() for part in parts if part.strip()][:20]


def _parse_year(raw_date: str | None) -> int | None:
    if not raw_date:
        return None
    match = _YEAR_RE.search(raw_date)
    if not match:
        return None
    year = int(match.group(0))
    return year if 1900 <= year <= 2100 else None


def _chunk_page_text(text: str) -> list[tuple[str, int, int]]:
    """Split a single page's extracted text into overlapping chunks with offsets."""
    if not text.strip():
        return []
    chunks: list[tuple[str, int, int]] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + CHUNK_SIZE, length)
        slice_text = text[start:end]
        if slice_text.strip():
            chunks.append((slice_text, start, end))
        if end >= length:
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return chunks


def extract_document_job(db: Session, job: ProcessingJob, settings: Settings) -> None:
    """Worker handler for `extract_pdf` jobs using PyMuPDF."""
    if not job.document_id:
        raise ValueError("extract_pdf job is missing document_id")

    document = db.get(Document, job.document_id)
    if document is None or document.project_id != job.project_id:
        raise ValueError(f"Document '{job.document_id}' does not exist in project '{job.project_id}'")
    doc_id = str(document.id)

    pdf_path = resolve_document_path(settings, document.storage_path)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Original PDF file is missing at managed storage path")

    document.extraction_status = "extracting"
    document.extraction_error = None
    document.updated_at = utc_now()
    job.progress = 15
    job.updated_at = utc_now()
    db.commit()

    extracted_pages: list[tuple[int, str, str, dict[str, object]]] = []
    warnings: list[str] = []
    scanned_pages: list[int] = []
    empty_pages: list[int] = []

    try:
        with pymupdf.open(pdf_path) as pdf:
            metadata = pdf.metadata or {}
            page_count = len(pdf)
            if page_count == 0:
                raise ValueError("PDF contains zero pages")

            for page_index in range(page_count):
                page = pdf.load_page(page_index)
                raw_text = page.get_text("text") or ""
                cleaned_text = _clean_extracted_pdf_text(raw_text)
                image_count = len(page.get_images(full=True))

                if len(cleaned_text) >= LOW_TEXT_CHAR_THRESHOLD:
                    page_status = "success"
                    page_meta: dict[str, object] = {"image_count": image_count, "char_count": len(cleaned_text)}
                elif image_count > 0:
                    page_status = "empty"
                    scanned_pages.append(page_index + 1)
                    page_meta = {
                        "image_count": image_count,
                        "char_count": len(cleaned_text),
                        "needs_ocr": True,
                        "warning": (
                            "Little or no extractable text found; embedded image content may be "
                            "scanned text. OCR was not performed."
                        ),
                    }
                else:
                    page_status = "empty"
                    empty_pages.append(page_index + 1)
                    page_meta = {
                        "image_count": 0,
                        "char_count": len(cleaned_text),
                        "warning": "No extractable text found on this page.",
                    }

                extracted_pages.append((page_index, cleaned_text, page_status, page_meta))
    except (pymupdf.FileDataError, RuntimeError, OSError, ValueError) as exc:
        document.extraction_status = "failed"
        document.extraction_error = f"PDF extraction failed: {exc}"[:2000]
        document.updated_at = utc_now()
        db.commit()
        raise RuntimeError(document.extraction_error) from exc

    if scanned_pages:
        preview = ", ".join(str(p) for p in scanned_pages[:10])
        suffix = "..." if len(scanned_pages) > 10 else ""
        warnings.append(
            f"Pages [{preview}{suffix}] contain images with little/no extractable text (OCR was not performed)."
        )
    if empty_pages:
        preview = ", ".join(str(p) for p in empty_pages[:10])
        suffix = "..." if len(empty_pages) > 10 else ""
        warnings.append(f"Pages [{preview}{suffix}] contained no extractable text.")

    document.extraction_status = "indexing"
    document.updated_at = utc_now()
    job.progress = 75
    job.updated_at = utc_now()
    db.commit()

    try:
        remove_document_from_index(db, document.id, commit=False)
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        db.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))

        raw_title = (metadata.get("title") or "").strip()
        if not document.title and raw_title:
            document.title = raw_title[:500]
        if not document.authors_json:
            document.authors_json = _parse_authors(metadata.get("author"))
        if document.publication_year is None:
            document.publication_year = _parse_year(metadata.get("creationDate"))

        document.page_count = len(extracted_pages)
        document.extraction_warnings_json = warnings

        global_chunk_index = 0
        now = utc_now()
        for page_index, text, page_status, page_meta in extracted_pages:
            page_record = DocumentPage(
                document_id=document.id,
                page_index=page_index,
                extracted_text=text,
                extraction_status=page_status,
                extraction_metadata_json=page_meta,
            )
            db.add(page_record)
            db.flush()

            for chunk_text, char_start, char_end in _chunk_page_text(text):
                db.add(
                    DocumentChunk(
                        document_id=document.id,
                        page_id=page_record.id,
                        chunk_index=global_chunk_index,
                        content=chunk_text,
                        char_start=char_start,
                        char_end=char_end,
                        token_count=len(chunk_text.split()),
                        created_at=now,
                    )
                )
                global_chunk_index += 1

        document.extraction_status = "ready"
        document.extraction_error = None
        document.updated_at = utc_now()
        db.flush()
        index_document_chunks(db, document.id, commit=False)
        if (
            scanned_pages
            and settings.ocr_enabled
            and settings.ocr_auto_enqueue
            and settings.environment != "test"
            and is_ocr_available(settings)[0]
        ):
            enqueue_job(
                db,
                project_id=document.project_id,
                document_id=document.id,
                job_type="ocr_pdf",
                payload={"page_indexes": [p - 1 for p in scanned_pages]},
                commit=False,
            )
        db.commit()
        if settings.environment != "test" and settings.auto_embed_on_extract:
            try:
                index_document_embeddings(db, settings, doc_id, commit=True)
            except Exception as exc:
                db.rollback()
                logger.info("Non-fatal embedding skip for document %s: %s", doc_id, exc)
        logger.info(
            "Extracted document %s (%d pages, %d chunks)",
            doc_id,
            len(extracted_pages),
            global_chunk_index,
        )
    except SQLAlchemyError as exc:
        db.rollback()
        failed_doc = db.get(Document, doc_id)
        if failed_doc is not None:
            failed_doc.extraction_status = "failed"
            failed_doc.extraction_error = f"Database persistence failed during extraction: {exc}"[:2000]
            failed_doc.updated_at = utc_now()
            db.commit()
        raise


def enqueue_document_ocr(
    db: Session,
    settings: Settings,
    document_id: str,
    *,
    force_all: bool = False,
) -> ProcessingJobResponse:
    """Queue an asynchronous OCR job for a document while keeping the original PDF readable."""
    document = db.get(Document, document_id)
    if document is None:
        raise AppError("document_not_found", f"Document '{document_id}' was not found.", 404)
    available, reason = is_ocr_available(settings)
    if not available:
        raise AppError(
            "ocr_unavailable",
            f"OCR engine is unavailable ({reason}). Enable RESEARCHPILOT_OCR_ENABLED or install rapidocr-onnxruntime/tesseract.",
            409,
        )
    job = enqueue_job(
        db,
        project_id=document.project_id,
        document_id=document.id,
        job_type="ocr_pdf",
        payload={"force_all": force_all},
        commit=True,
    )
    return ProcessingJobResponse.model_validate(job)


def ocr_document_job(
    db: Session,
    job: ProcessingJob,
    settings: Settings,
    *,
    ocr_engine: Any = None,
) -> None:
    """Worker handler for `ocr_pdf` jobs on scanned/low-text PDF pages."""
    if not job.document_id:
        raise ValueError("ocr_pdf job is missing document_id")
    document = db.get(Document, job.document_id)
    if document is None or document.project_id != job.project_id:
        raise ValueError(f"Document '{job.document_id}' does not exist in project '{job.project_id}'")
    doc_id = str(document.id)

    pdf_path = resolve_document_path(settings, document.storage_path)
    if not pdf_path.is_file():
        raise FileNotFoundError("Original PDF file is missing at managed storage path")

    payload = job.payload_json or {}
    force_all = bool(payload.get("force_all", False))
    requested_indexes = payload.get("page_indexes")
    pages = list(
        db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id)
            .order_by(DocumentPage.page_index.asc())
        )
    )
    if not pages:
        return

    target_indexes: set[int]
    if isinstance(requested_indexes, list) and requested_indexes:
        target_indexes = {int(i) for i in requested_indexes}
    elif force_all:
        target_indexes = {p.page_index for p in pages}
    else:
        target_indexes = {
            p.page_index
            for p in pages
            if p.extraction_status == "empty" or bool((p.extraction_metadata_json or {}).get("needs_ocr"))
        }

    if not target_indexes:
        return

    ocr_pages_done: list[int] = []
    used_engine = "rapidocr-onnxruntime"
    with pymupdf.open(pdf_path) as pdf:
        total_targets = max(1, len(target_indexes))
        processed = 0
        for page_rec in pages:
            if page_rec.page_index not in target_indexes or page_rec.page_index >= len(pdf):
                continue
            pdf_page = pdf.load_page(page_rec.page_index)
            ocr_text, engine_name = ocr_pdf_page(pdf_page, settings, ocr_engine=ocr_engine)
            used_engine = engine_name
            meta = dict(page_rec.extraction_metadata_json or {})
            meta["ocr_performed"] = True
            meta["ocr_engine"] = engine_name
            meta["needs_ocr"] = False
            meta.pop("warning", None)
            cleaned = ocr_text.replace("\x00", "").strip()
            if len(cleaned) >= LOW_TEXT_CHAR_THRESHOLD:
                page_rec.extracted_text = cleaned
                page_rec.extraction_status = "success"
                meta["char_count"] = len(cleaned)
                ocr_pages_done.append(page_rec.page_index + 1)
            else:
                meta["warning"] = f"OCR ran via {engine_name} but detected insufficient text."
            page_rec.extraction_metadata_json = meta
            processed += 1
            job.progress = min(85, int((processed / total_targets) * 75) + 10)
            job.updated_at = utc_now()

    # Rebuild chunks and search indexes across updated pages
    remove_document_from_index(db, document.id, commit=False)
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    global_chunk_index = 0
    now = utc_now()
    for page_rec in pages:
        for chunk_text, char_start, char_end in _chunk_page_text(page_rec.extracted_text or ""):
            db.add(
                DocumentChunk(
                    document_id=document.id,
                    page_id=page_rec.id,
                    chunk_index=global_chunk_index,
                    content=chunk_text,
                    char_start=char_start,
                    char_end=char_end,
                    token_count=len(chunk_text.split()),
                    created_at=now,
                )
            )
            global_chunk_index += 1

    # Update document warnings cleanly so non-OCR notices are replaced once OCR completes
    updated_warnings = [
        w
        for w in (document.extraction_warnings_json or [])
        if "OCR was not performed" not in w
    ]
    if ocr_pages_done:
        preview = ", ".join(str(p) for p in ocr_pages_done[:10])
        suffix = "..." if len(ocr_pages_done) > 10 else ""
        updated_warnings.append(
            f"OCR completed on page(s) [{preview}{suffix}] via {used_engine}."
        )
    document.extraction_warnings_json = updated_warnings
    document.updated_at = utc_now()
    db.flush()
    index_document_chunks(db, document.id, commit=False)
    db.commit()

    if settings.environment != "test" and settings.auto_embed_on_extract:
        try:
            index_document_embeddings(db, settings, document.id, commit=True)
        except Exception as exc:
            logger.info("Non-fatal OCR embedding skip for document %s: %s", document.id, exc)
            db.rollback()
