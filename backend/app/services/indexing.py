import logging

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.document import ChunkEmbedding, Document, DocumentChunk
from app.models.job import ProcessingJob
from app.services.ai.base import AIProvider, AIProviderError
from app.services.ai.ollama import OllamaProvider

logger = logging.getLogger("researchpilot.indexing")


def remove_document_from_index(db: Session, document_id: str, *, commit: bool = False) -> None:
    db.execute(
        text("DELETE FROM document_chunks_fts WHERE document_id = :document_id"),
        {"document_id": document_id},
    )
    if commit:
        db.commit()


def remove_project_from_index(db: Session, project_id: str, *, commit: bool = False) -> None:
    db.execute(
        text("DELETE FROM document_chunks_fts WHERE project_id = :project_id"),
        {"project_id": project_id},
    )
    if commit:
        db.commit()


def index_document_chunks(db: Session, document_id: str, *, commit: bool = False) -> int:
    """Replace FTS5 entries for a document from its persisted DocumentChunk rows."""
    remove_document_from_index(db, document_id, commit=False)

    document = db.get(Document, document_id)
    if document is None:
        if commit:
            db.commit()
        return 0

    chunks = list(
        db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document.id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
    )
    if not chunks:
        if commit:
            db.commit()
        return 0

    title = document.title or document.original_filename
    authors = ", ".join(document.authors_json or [])

    for chunk in chunks:
        db.execute(
            text(
                """
                INSERT INTO document_chunks_fts
                    (chunk_id, document_id, project_id, content, document_title, authors)
                VALUES (:chunk_id, :document_id, :project_id, :content, :document_title, :authors)
                """
            ),
            {
                "chunk_id": chunk.id,
                "document_id": document.id,
                "project_id": document.project_id,
                "content": chunk.content,
                "document_title": title,
                "authors": authors,
            },
        )

    if commit:
        db.commit()
    return len(chunks)


def rebuild_project_index(db: Session, project_id: str) -> int:
    """Rebuild FTS5 entries for all ready documents in a project."""
    remove_project_from_index(db, project_id, commit=False)
    ready_docs = list(
        db.scalars(
            select(Document.id).where(
                Document.project_id == project_id,
                Document.extraction_status == "ready",
            )
        )
    )
    total = 0
    for doc_id in ready_docs:
        total += index_document_chunks(db, doc_id, commit=False)
    db.commit()
    return total


def rebuild_index_job(db: Session, job: ProcessingJob) -> None:
    """Worker handler for `rebuild_index` jobs."""
    if job.document_id:
        index_document_chunks(db, job.document_id, commit=True)
    else:
        rebuild_project_index(db, job.project_id)


def index_document_embeddings(
    db: Session,
    settings: Settings,
    document_id: str,
    *,
    commit: bool = False,
    provider_override: AIProvider | None = None,
) -> int:
    """Generate and persist dense chunk embeddings without holding SQLite write locks during I/O."""
    chunks = list(
        db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
    )
    if not chunks:
        if db.get(Document, document_id) is None:
            return 0
        db.execute(delete(ChunkEmbedding).where(ChunkEmbedding.document_id == document_id))
        if commit:
            db.commit()
        return 0

    chunk_pairs = [(c.id, c.content[:2000]) for c in chunks]
    provider = provider_override or OllamaProvider(settings)
    model_name = getattr(provider, "default_embed_model", settings.ollama_embed_model)

    # Compute all embedding vectors in memory BEFORE starting any SQLite write transaction.
    computed: list[tuple[str, list[float]]] = []
    batch_size = 16
    for i in range(0, len(chunk_pairs), batch_size):
        batch = chunk_pairs[i : i + batch_size]
        texts = [txt for _, txt in batch]
        try:
            vectors = provider.embed(texts, model=model_name)
        except AIProviderError as exc:
            logger.info("Skipping embeddings for document %s: %s", document_id, exc)
            return 0
        for (chunk_id, _), vec in zip(batch, vectors, strict=True):
            computed.append((chunk_id, vec))

    if db.get(Document, document_id) is None:
        return 0
    db.execute(delete(ChunkEmbedding).where(ChunkEmbedding.document_id == document_id))
    for chunk_id, vec in computed:
        db.add(
            ChunkEmbedding(
                chunk_id=chunk_id,
                document_id=document_id,
                model=model_name,
                dimensions=len(vec),
                vector_json=vec,
            )
        )

    if commit:
        db.commit()
    return len(computed)


def rebuild_project_embeddings(
    db: Session,
    settings: Settings,
    project_id: str,
    *,
    provider_override: AIProvider | None = None,
) -> int:
    """Build or refresh dense semantic embeddings for all ready papers in a project."""
    ready_docs = list(
        db.scalars(
            select(Document.id).where(
                Document.project_id == project_id,
                Document.extraction_status == "ready",
            )
        )
    )
    total = 0
    for doc_id in ready_docs:
        total += index_document_embeddings(
            db, settings, doc_id, commit=True, provider_override=provider_override
        )
    return total
