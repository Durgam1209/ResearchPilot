from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.annotation import Highlight, Note
from app.schemas.annotation import (
    HighlightCreate,
    HighlightUpdate,
    NoteCreate,
    NoteUpdate,
)
from app.services.documents import get_document_or_404
from app.services.projects import get_project_or_404


def list_project_notes(db: Session, project_id: str) -> list[Note]:
    get_project_or_404(db, project_id)
    return list(
        db.scalars(
            select(Note)
            .where(Note.project_id == project_id)
            .order_by(Note.updated_at.desc(), Note.created_at.desc())
        )
    )


def list_document_notes(db: Session, document_id: str) -> list[Note]:
    get_document_or_404(db, document_id)
    return list(
        db.scalars(
            select(Note)
            .where(Note.document_id == document_id)
            .order_by(Note.updated_at.desc(), Note.created_at.desc())
        )
    )


def create_project_note(
    db: Session,
    project_id: str,
    payload: NoteCreate,
    *,
    document_id: str | None = None,
) -> Note:
    get_project_or_404(db, project_id)
    if document_id is not None:
        doc = get_document_or_404(db, document_id)
        if doc.project_id != project_id:
            raise AppError("document_not_in_project", "Document does not belong to this project.", 404)
    now = utc_now()
    note = Note(
        project_id=project_id,
        document_id=document_id,
        page_index=payload.page_index,
        title=payload.title,
        content=payload.content,
        created_at=now,
        updated_at=now,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def create_document_note(db: Session, document_id: str, payload: NoteCreate) -> Note:
    doc = get_document_or_404(db, document_id)
    return create_project_note(db, doc.project_id, payload, document_id=doc.id)


def update_note(db: Session, note_id: str, payload: NoteUpdate) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise AppError("note_not_found", f"Note '{note_id}' was not found.", 404)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(note, field, value)
    if updates:
        note.updated_at = utc_now()
        db.commit()
        db.refresh(note)
    return note


def delete_note(db: Session, note_id: str) -> None:
    note = db.get(Note, note_id)
    if note is None:
        raise AppError("note_not_found", f"Note '{note_id}' was not found.", 404)
    db.delete(note)
    db.commit()


def list_document_highlights(db: Session, document_id: str) -> list[Highlight]:
    get_document_or_404(db, document_id)
    return list(
        db.scalars(
            select(Highlight)
            .where(Highlight.document_id == document_id)
            .order_by(Highlight.page_index.asc(), Highlight.start_offset.asc(), Highlight.created_at.asc())
        )
    )


def create_highlight(db: Session, document_id: str, payload: HighlightCreate) -> Highlight:
    get_document_or_404(db, document_id)
    highlight = Highlight(
        document_id=document_id,
        page_index=payload.page_index,
        selected_text=payload.selected_text,
        start_offset=payload.start_offset,
        end_offset=payload.end_offset,
        color=payload.color,
        note=payload.note,
        created_at=utc_now(),
    )
    db.add(highlight)
    db.commit()
    db.refresh(highlight)
    return highlight


def update_highlight(db: Session, highlight_id: str, payload: HighlightUpdate) -> Highlight:
    highlight = db.get(Highlight, highlight_id)
    if highlight is None:
        raise AppError("highlight_not_found", f"Highlight '{highlight_id}' was not found.", 404)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(highlight, field, value)
    if updates:
        db.commit()
        db.refresh(highlight)
    return highlight


def delete_highlight(db: Session, highlight_id: str) -> None:
    highlight = db.get(Highlight, highlight_id)
    if highlight is None:
        raise AppError("highlight_not_found", f"Highlight '{highlight_id}' was not found.", 404)
    db.delete(highlight)
    db.commit()
