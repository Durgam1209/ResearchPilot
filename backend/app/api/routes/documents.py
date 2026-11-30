from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.annotation import DocumentSearchResponse
from app.schemas.document import (
    DocumentListResponse,
    DocumentPageResponse,
    DocumentPagesResponse,
    DocumentResponse,
    DocumentUpdate,
    ProcessingJobResponse,
)
from app.services import documents as document_service
from app.services.extraction import enqueue_document_ocr

router = APIRouter(tags=["documents"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.post(
    "/projects/{project_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_project_document(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    allow_duplicate: bool = Form(default=False),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    settings = _get_settings(request)
    content = await file.read()
    return document_service.upload_document(
        db,
        settings,
        project_id=project_id,
        filename=file.filename or "document.pdf",
        content=content,
        allow_duplicate=allow_duplicate,
    )


@router.get("/projects/{project_id}/documents", response_model=DocumentListResponse)
def list_project_documents_endpoint(
    project_id: str,
    extraction_status: str | None = Query(default=None),
    reading_status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    items = document_service.list_project_documents(
        db,
        project_id,
        extraction_status=extraction_status,
        reading_status=reading_status,
        search=search,
        sort=sort,
    )
    return DocumentListResponse(items=items, total=len(items))


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document_endpoint(
    document_id: str,
    db: Session = Depends(get_db),
) -> DocumentResponse:
    return document_service.get_document_detail(db, document_id)


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
def update_document_endpoint(
    document_id: str,
    payload: DocumentUpdate,
    db: Session = Depends(get_db),
) -> DocumentResponse:
    return document_service.update_document(db, document_id, payload)


@router.get("/documents/{document_id}/file")
def download_document_file_endpoint(
    document_id: str,
    request: Request,
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> FileResponse:
    settings = _get_settings(request)
    document, file_path = document_service.get_document_file_info(db, settings, document_id)
    disposition = "attachment" if download else "inline"
    safe_name = document.original_filename.replace('"', "")
    return FileResponse(
        path=file_path,
        media_type=document.mime_type,
        headers={"Content-Disposition": f'{disposition}; filename="{safe_name}"'},
    )


@router.get("/documents/{document_id}/pages", response_model=DocumentPagesResponse)
@router.get("/documents/{document_id}/text", response_model=DocumentPagesResponse)
def get_document_pages_endpoint(
    document_id: str,
    db: Session = Depends(get_db),
) -> DocumentPagesResponse:
    pages = document_service.get_document_pages(db, document_id)
    return DocumentPagesResponse(
        document_id=document_id,
        page_count=len(pages),
        pages=pages,
    )


@router.get("/documents/{document_id}/pages/{page_number}", response_model=DocumentPageResponse)
def get_document_page_endpoint(
    document_id: str,
    page_number: int,
    db: Session = Depends(get_db),
) -> DocumentPageResponse:
    return document_service.get_document_page(db, document_id, page_number)


@router.get("/documents/{document_id}/search", response_model=DocumentSearchResponse)
def search_document_endpoint(
    document_id: str,
    q: str = Query(default="", max_length=300),
    db: Session = Depends(get_db),
) -> DocumentSearchResponse:
    return document_service.search_document_pages(db, document_id, q)


@router.post(
    "/documents/{document_id}/ocr",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_document_ocr_endpoint(
    document_id: str,
    request: Request,
    force_all: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    """Queue asynchronous OCR extraction for scanned/low-text PDF pages."""
    return enqueue_document_ocr(db, _get_settings(request), document_id, force_all=force_all)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document_endpoint(
    document_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    settings = _get_settings(request)
    document_service.delete_document(db, settings, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
