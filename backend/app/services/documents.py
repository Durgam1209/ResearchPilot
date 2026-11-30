import hashlib
from pathlib import Path
import time

from sqlalchemy import or_, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import new_uuid, utc_now
from app.models.document import Document, DocumentPage
from app.models.job import ProcessingJob
from app.schemas.annotation import DocumentSearchMatch, DocumentSearchResponse
from app.schemas.document import (
    DocumentPageResponse,
    DocumentResponse,
    DocumentUpdate,
    ProcessingJobResponse,
)
from app.services.indexing import index_document_chunks, remove_document_from_index
from app.services.projects import get_project_or_404
from app.services.storage import (
    delete_document_file,
    resolve_document_path,
    write_document_bytes,
)
from app.workers.queue import enqueue_job


def serialize_document(document: Document, latest_job: ProcessingJob | None = None) -> DocumentResponse:
    return DocumentResponse(
        id=document.id,
        project_id=document.project_id,
        original_filename=document.original_filename,
        mime_type=document.mime_type,
        file_size=document.file_size,
        sha256=document.sha256,
        title=document.title,
        authors=list(document.authors_json or []),
        publication_year=document.publication_year,
        page_count=document.page_count,
        extraction_status=document.extraction_status,  # type: ignore[arg-type]
        extraction_error=document.extraction_error,
        extraction_warnings=list(document.extraction_warnings_json or []),
        reading_status=document.reading_status,  # type: ignore[arg-type]
        tags=list(document.tags_json or []),
        last_opened_at=document.last_opened_at,
        created_at=document.created_at,
        updated_at=document.updated_at,
        latest_job=ProcessingJobResponse.model_validate(latest_job) if latest_job else None,
    )


def _latest_jobs_for_documents(db: Session, document_ids: list[str]) -> dict[str, ProcessingJob]:
    if not document_ids:
        return {}
    jobs = list(
        db.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.document_id.in_(document_ids))
            .order_by(ProcessingJob.created_at.desc())
        )
    )
    latest: dict[str, ProcessingJob] = {}
    for job in jobs:
        if job.document_id and job.document_id not in latest:
            latest[job.document_id] = job
    return latest


def validate_pdf_upload(filename: str, content: bytes, settings: Settings) -> None:
    safe_name = Path(filename or "").name
    if not safe_name.lower().endswith(".pdf"):
        raise AppError("invalid_file_type", "Only PDF (.pdf) files are supported.", 400)
    if not content:
        raise AppError("empty_file", "The uploaded PDF file is empty.", 400)
    if len(content) > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise AppError(
            "file_too_large",
            f"File exceeds the maximum allowed upload size of {max_mb} MB.",
            413,
        )
    if b"%PDF-" not in content[:1024]:
        raise AppError(
            "invalid_pdf_header",
            "The uploaded file does not appear to be a valid PDF document.",
            400,
        )


def upload_document(
    db: Session,
    settings: Settings,
    *,
    project_id: str,
    filename: str,
    content: bytes,
    allow_duplicate: bool = False,
) -> DocumentResponse:
    get_project_or_404(db, project_id)
    validate_pdf_upload(filename, content, settings)

    digest = hashlib.sha256(content).hexdigest()
    existing = db.scalar(
        select(Document)
        .where(Document.project_id == project_id, Document.sha256 == digest)
        .order_by(Document.created_at.desc())
        .limit(1)
    )
    if existing is not None and not allow_duplicate:
        latest_map = _latest_jobs_for_documents(db, [existing.id])
        raise AppError(
            "duplicate_document",
            f"'{existing.title or existing.original_filename}' already exists in this project.",
            409,
            details={"existing_document": serialize_document(existing, latest_map.get(existing.id)).model_dump(mode="json")},
        )

    document_id = new_uuid()
    safe_filename = Path(filename).name[:255] or "document.pdf"
    storage_path = write_document_bytes(settings, document_id, content)
    now = utc_now()

    for attempt in range(4):
        document = Document(
            id=document_id,
            project_id=project_id,
            original_filename=safe_filename,
            storage_path=storage_path,
            mime_type="application/pdf",
            file_size=len(content),
            sha256=digest,
            extraction_status="queued",
            reading_status="unread",
            authors_json=[],
            extraction_warnings_json=[],
            tags_json=[],
            created_at=now,
            updated_at=now,
        )
        try:
            db.add(document)
            db.flush()
            job = enqueue_job(
                db,
                project_id=project_id,
                document_id=document.id,
                job_type="extract_pdf",
                payload={"document_id": document.id},
                commit=False,
            )
            db.commit()
            db.refresh(document)
            db.refresh(job)
            return serialize_document(document, job)
        except OperationalError as exc:
            db.rollback()
            if "locked" in str(exc).lower() and attempt < 3:
                time.sleep(0.15 * (attempt + 1))
                continue
            delete_document_file(settings, storage_path)
            raise
        except SQLAlchemyError:
            db.rollback()
            delete_document_file(settings, storage_path)
            raise

    delete_document_file(settings, storage_path)
    raise AppError("database_busy", "Database is temporarily busy; please retry upload.", 503)


def list_project_documents(
    db: Session,
    project_id: str,
    *,
    extraction_status: str | None = None,
    reading_status: str | None = None,
    search: str | None = None,
    sort: str = "newest",
) -> list[DocumentResponse]:
    get_project_or_404(db, project_id)
    stmt = select(Document).where(Document.project_id == project_id)

    if extraction_status and extraction_status != "all":
        if extraction_status == "processing":
            stmt = stmt.where(
                Document.extraction_status.in_(["uploaded", "queued", "extracting", "indexing"])
            )
        else:
            stmt = stmt.where(Document.extraction_status == extraction_status)

    if reading_status and reading_status != "all":
        stmt = stmt.where(Document.reading_status == reading_status)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Document.title.ilike(pattern),
                Document.original_filename.ilike(pattern),
            )
        )

    if sort == "title":
        stmt = stmt.order_by(Document.title.asc(), Document.original_filename.asc())
    elif sort == "oldest":
        stmt = stmt.order_by(Document.created_at.asc())
    else:
        stmt = stmt.order_by(Document.created_at.desc())

    docs = list(db.scalars(stmt))
    latest_jobs = _latest_jobs_for_documents(db, [doc.id for doc in docs])
    return [serialize_document(doc, latest_jobs.get(doc.id)) for doc in docs]


def get_document_or_404(db: Session, document_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise AppError("document_not_found", f"Document '{document_id}' was not found.", 404)
    return document


def get_document_detail(db: Session, document_id: str) -> DocumentResponse:
    document = get_document_or_404(db, document_id)
    latest_jobs = _latest_jobs_for_documents(db, [document.id])
    return serialize_document(document, latest_jobs.get(document.id))


def update_document(db: Session, document_id: str, payload: DocumentUpdate) -> DocumentResponse:
    document = get_document_or_404(db, document_id)
    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates:
        document.title = updates["title"]
    if "authors" in updates:
        document.authors_json = updates["authors"] or []
    if "publication_year" in updates:
        document.publication_year = updates["publication_year"]
    if "reading_status" in updates and updates["reading_status"] is not None:
        document.reading_status = updates["reading_status"]
    if "tags" in updates:
        document.tags_json = updates["tags"] or []
    if updates:
        document.updated_at = utc_now()
        db.flush()
        if document.extraction_status == "ready" and ("title" in updates or "authors" in updates):
            index_document_chunks(db, document.id, commit=False)
        db.commit()
        db.refresh(document)
    latest_jobs = _latest_jobs_for_documents(db, [document.id])
    return serialize_document(document, latest_jobs.get(document.id))


def get_document_file_info(db: Session, settings: Settings, document_id: str) -> tuple[Document, Path]:
    document = get_document_or_404(db, document_id)
    file_path = resolve_document_path(settings, document.storage_path)
    if not file_path.is_file():
        raise AppError("document_file_missing", "Original PDF file could not be found on disk.", 404)
    document.last_opened_at = utc_now()
    db.commit()
    return document, file_path


def get_document_pages(db: Session, document_id: str) -> list[DocumentPageResponse]:
    get_document_or_404(db, document_id)
    pages = list(
        db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_index.asc())
        )
    )
    return [
        DocumentPageResponse(
            id=page.id,
            document_id=page.document_id,
            page_index=page.page_index,
            page_number=page.page_index + 1,
            extracted_text=page.extracted_text,
            extraction_status=page.extraction_status,  # type: ignore[arg-type]
            extraction_metadata=page.extraction_metadata_json,
        )
        for page in pages
    ]


def get_document_page(db: Session, document_id: str, page_number: int) -> DocumentPageResponse:
    if page_number < 1:
        raise AppError("page_out_of_range", "Page number must be at least 1.", 404)
    get_document_or_404(db, document_id)
    page = db.scalar(
        select(DocumentPage).where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_index == page_number - 1,
        )
    )
    if page is None:
        raise AppError(
            "page_out_of_range",
            f"Extracted page {page_number} is not available for this document.",
            404,
        )
    return DocumentPageResponse(
        id=page.id,
        document_id=page.document_id,
        page_index=page.page_index,
        page_number=page.page_index + 1,
        extracted_text=page.extracted_text,
        extraction_status=page.extraction_status,  # type: ignore[arg-type]
        extraction_metadata=page.extraction_metadata_json,
    )


def search_document_pages(db: Session, document_id: str, query: str) -> DocumentSearchResponse:
    get_document_or_404(db, document_id)
    cleaned_query = query.strip()
    if not cleaned_query:
        return DocumentSearchResponse(
            document_id=document_id,
            query="",
            total_matches=0,
            matches=[],
        )

    needle = cleaned_query.casefold()
    pages = list(
        db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_index.asc())
        )
    )

    matches: list[DocumentSearchMatch] = []
    total_matches = 0
    for page in pages:
        haystack = page.extracted_text.casefold()
        count = haystack.count(needle)
        if count == 0:
            continue
        first_offset = haystack.find(needle)
        snippet_start = max(0, first_offset - 70)
        snippet_end = min(len(page.extracted_text), first_offset + len(cleaned_query) + 110)
        prefix = "..." if snippet_start > 0 else ""
        suffix = "..." if snippet_end < len(page.extracted_text) else ""
        snippet = f"{prefix}{page.extracted_text[snippet_start:snippet_end].strip()}{suffix}"

        total_matches += count
        matches.append(
            DocumentSearchMatch(
                page_id=page.id,
                page_index=page.page_index,
                page_number=page.page_index + 1,
                match_count=count,
                snippet=snippet,
                first_offset=first_offset,
            )
        )

    return DocumentSearchResponse(
        document_id=document_id,
        query=cleaned_query,
        total_matches=total_matches,
        matches=matches,
    )


def delete_document(db: Session, settings: Settings, document_id: str) -> None:
    document = get_document_or_404(db, document_id)
    storage_path = document.storage_path
    remove_document_from_index(db, document.id, commit=False)
    db.delete(document)
    db.commit()
    delete_document_file(settings, storage_path)


def retry_extraction_job(db: Session, job_id: str) -> ProcessingJob:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise AppError("job_not_found", f"Processing job '{job_id}' was not found.", 404)
    if job.status == "running":
        raise AppError("job_already_running", "Cannot retry a job that is currently running.", 409)

    now = utc_now()
    job.status = "queued"
    job.attempts = 0
    job.progress = 0
    job.error_message = None
    job.worker_id = None
    job.lease_expires_at = None
    job.started_at = None
    job.finished_at = None
    job.updated_at = now

    if job.document_id:
        document = db.get(Document, job.document_id)
        if document is not None:
            document.extraction_status = "queued"
            document.extraction_error = None
            document.updated_at = now

    db.commit()
    db.refresh(job)
    return job
