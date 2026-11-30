from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.annotation import (
    HighlightCreate,
    HighlightListResponse,
    HighlightResponse,
    HighlightUpdate,
    NoteCreate,
    NoteListResponse,
    NoteResponse,
    NoteUpdate,
)
from app.services import annotations as annotation_service

router = APIRouter(tags=["annotations"])


@router.get("/projects/{project_id}/notes", response_model=NoteListResponse)
def list_project_notes_endpoint(
    project_id: str,
    db: Session = Depends(get_db),
) -> NoteListResponse:
    notes = annotation_service.list_project_notes(db, project_id)
    return NoteListResponse(
        items=[NoteResponse.model_validate(item) for item in notes],
        total=len(notes),
    )


@router.post("/projects/{project_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_project_note_endpoint(
    project_id: str,
    payload: NoteCreate,
    db: Session = Depends(get_db),
) -> NoteResponse:
    note = annotation_service.create_project_note(db, project_id, payload)
    return NoteResponse.model_validate(note)


@router.get("/documents/{document_id}/notes", response_model=NoteListResponse)
def list_document_notes_endpoint(
    document_id: str,
    db: Session = Depends(get_db),
) -> NoteListResponse:
    notes = annotation_service.list_document_notes(db, document_id)
    return NoteListResponse(
        items=[NoteResponse.model_validate(item) for item in notes],
        total=len(notes),
    )


@router.post("/documents/{document_id}/notes", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
def create_document_note_endpoint(
    document_id: str,
    payload: NoteCreate,
    db: Session = Depends(get_db),
) -> NoteResponse:
    note = annotation_service.create_document_note(db, document_id, payload)
    return NoteResponse.model_validate(note)


@router.patch("/notes/{note_id}", response_model=NoteResponse)
def update_note_endpoint(
    note_id: str,
    payload: NoteUpdate,
    db: Session = Depends(get_db),
) -> NoteResponse:
    note = annotation_service.update_note(db, note_id, payload)
    return NoteResponse.model_validate(note)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note_endpoint(
    note_id: str,
    db: Session = Depends(get_db),
) -> Response:
    annotation_service.delete_note(db, note_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents/{document_id}/highlights", response_model=HighlightListResponse)
def list_document_highlights_endpoint(
    document_id: str,
    db: Session = Depends(get_db),
) -> HighlightListResponse:
    highlights = annotation_service.list_document_highlights(db, document_id)
    return HighlightListResponse(
        items=[HighlightResponse.model_validate(item) for item in highlights],
        total=len(highlights),
    )


@router.post(
    "/documents/{document_id}/highlights",
    response_model=HighlightResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_highlight_endpoint(
    document_id: str,
    payload: HighlightCreate,
    db: Session = Depends(get_db),
) -> HighlightResponse:
    highlight = annotation_service.create_highlight(db, document_id, payload)
    return HighlightResponse.model_validate(highlight)


@router.patch("/highlights/{highlight_id}", response_model=HighlightResponse)
def update_highlight_endpoint(
    highlight_id: str,
    payload: HighlightUpdate,
    db: Session = Depends(get_db),
) -> HighlightResponse:
    highlight = annotation_service.update_highlight(db, highlight_id, payload)
    return HighlightResponse.model_validate(highlight)


@router.delete("/highlights/{highlight_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_highlight_endpoint(
    highlight_id: str,
    db: Session = Depends(get_db),
) -> Response:
    annotation_service.delete_highlight(db, highlight_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
