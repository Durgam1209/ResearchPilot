from dataclasses import dataclass
import math
import re
import time
import unicodedata

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models.document import Document, DocumentChunk, DocumentPage
from app.services.ai.telemetry import record_retrieval_latency
from app.services.projects import get_project_or_404
from app.services.search import build_fts_query, semantic_search_chunks

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for", "from",
    "how", "in", "is", "it", "of", "on", "or", "paper", "papers", "say", "tell",
    "that", "the", "their", "these", "this", "to", "was", "what", "when", "where",
    "which", "who", "why", "with",
}
_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{1,}")
_REF_LINE_RE = re.compile(r"^\s*(?:\[\d+\]|\d+\.)\s+[A-Z]")


@dataclass(frozen=True)
class RetrievedPassage:
    chunk_id: str
    document_id: str
    document_title: str
    page_id: str
    page_index: int
    page_number: int
    content: str
    score: float
    original_filename: str = ""


def _is_boilerplate_chunk(content: str) -> bool:
    """Detect pure bibliography/reference lists, LaTeXiT base64 XML blobs, or author-contact headers."""
    stripped = (content or "").strip()
    if len(stripped) < 40:
        return True
    lower = unicodedata.normalize("NFKC", stripped).casefold()
    if "<latexit" in lower or "</latexit>" in lower or "sha1_base64" in lower:
        # Check whether meaningful prose remains if XML tag is stripped
        prose = re.sub(r"<latexit\b[^>]*>.*?</latexit>", " ", stripped, flags=re.IGNORECASE | re.DOTALL)
        prose = re.sub(r"\s+", " ", prose).strip()
        if len(prose) < 180:
            return True
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    ref_lines = sum(1 for ln in lines if _REF_LINE_RE.match(ln))
    if ref_lines >= 3 or (lines and ref_lines / max(1, len(lines)) >= 0.45):
        return True
    if (
        ("corresponding author" in lower or "@" in lower)
        and len(stripped) < 350
        and not any(w in lower for w in ("abstract", "introduction", "propose", "method", "entropy", "accuracy"))
    ):
        return True
    return False


def validate_project_document_scope(
    db: Session,
    project_id: str,
    document_ids: list[str] | None,
) -> list[Document]:
    get_project_or_404(db, project_id)
    stmt = select(Document).where(Document.project_id == project_id)
    if document_ids:
        unique_ids = list(dict.fromkeys(document_ids))
        stmt = stmt.where(Document.id.in_(unique_ids))
        docs = list(db.scalars(stmt))
        if len(docs) != len(unique_ids):
            raise AppError(
                "document_scope_invalid",
                "One or more selected documents do not belong to this project.",
                404,
            )
        return docs
    return list(db.scalars(stmt))


def _keyword_terms(question: str) -> list[str]:
    terms: list[str] = []
    for match in _WORD_RE.finditer(question.lower()):
        word = match.group(0)
        if word not in _STOPWORDS and word not in terms:
            terms.append(word)
    return terms


def retrieve_evidence(
    db: Session,
    project_id: str,
    query: str,
    *,
    document_ids: list[str] | None = None,
    limit: int = 8,
    settings: Settings | None = None,
) -> list[RetrievedPassage]:
    """Retrieve deduplicated, project- and document-scoped evidence passages with balanced per-paper coverage."""
    t0 = time.monotonic()
    scoped_docs = validate_project_document_scope(db, project_id, document_ids)
    ready_docs = [doc for doc in scoped_docs if doc.extraction_status == "ready"]
    ready_doc_ids = {doc.id for doc in ready_docs}
    if not ready_doc_ids:
        return []

    per_doc_cap = (
        max(2, math.ceil(limit / len(ready_doc_ids)))
        if len(ready_doc_ids) >= 2
        else limit
    )
    by_doc: dict[str, dict[str, RetrievedPassage]] = {doc.id: {} for doc in ready_docs}
    collected_ids: set[str] = set()

    # 1. Primary lexical FTS5 retrieval using significant terms (with high pool so no single doc crowds out others)
    terms = _keyword_terms(query)
    if terms:
        fts_query = " OR ".join(f'"{t}"' for t in terms[:12])
    else:
        fts_query, _ = build_fts_query(query)

    if fts_query:
        rows = db.execute(
            text(
                """
                SELECT
                    dc.id AS chunk_id,
                    d.id AS document_id,
                    COALESCE(d.title, d.original_filename) AS document_title,
                    d.original_filename AS original_filename,
                    dp.id AS page_id,
                    dp.page_index AS page_index,
                    dc.content AS content,
                    bm25(document_chunks_fts, 1.0, 0.5, 0.3) AS rank_score
                FROM document_chunks_fts fts
                JOIN document_chunks dc ON dc.id = fts.chunk_id
                JOIN document_pages dp ON dp.id = dc.page_id
                JOIN documents d ON d.id = dc.document_id
                WHERE document_chunks_fts MATCH :fts_query
                  AND d.project_id = :project_id
                  AND d.extraction_status = 'ready'
                ORDER BY rank_score ASC, d.id ASC, dp.page_index ASC, dc.chunk_index ASC
                LIMIT :limit
                """
            ),
            {"fts_query": fts_query, "project_id": project_id, "limit": max(limit * 8, 48)},
        ).all()

        for row in rows:
            if row.document_id not in ready_doc_ids or _is_boilerplate_chunk(row.content):
                continue
            doc_bucket = by_doc[row.document_id]
            if len(doc_bucket) >= per_doc_cap:
                continue
            if row.chunk_id not in collected_ids:
                collected_ids.add(row.chunk_id)
                doc_bucket[row.chunk_id] = RetrievedPassage(
                    chunk_id=row.chunk_id,
                    document_id=row.document_id,
                    document_title=row.document_title,
                    original_filename=row.original_filename or "",
                    page_id=row.page_id,
                    page_index=row.page_index,
                    page_number=row.page_index + 1,
                    content=row.content,
                    score=round(max(0.01, -float(row.rank_score or 0.0)), 4),
                )

    # 1b. Hybrid semantic retrieval augmentation when dense embeddings exist and any doc lacks quota
    underfilled_docs = [did for did, b in by_doc.items() if len(b) < per_doc_cap]
    if settings is not None and underfilled_docs:
        sem_hits = semantic_search_chunks(
            db,
            settings,
            project_id,
            query,
            document_ids=underfilled_docs,
            limit=limit * 2,
        )
        for chunk, page, doc, sim in sem_hits:
            doc_bucket = by_doc.get(doc.id)
            if doc_bucket is None or len(doc_bucket) >= per_doc_cap:
                continue
            if chunk.id not in collected_ids:
                collected_ids.add(chunk.id)
                doc_bucket[chunk.id] = RetrievedPassage(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    document_title=doc.title or doc.original_filename,
                    original_filename=doc.original_filename or "",
                    page_id=page.id,
                    page_index=page.page_index,
                    page_number=page.page_index + 1,
                    content=chunk.content,
                    score=round(float(sim), 4),
                )

    # 2. Keyword-overlap supplement specifically for underfilled documents
    underfilled_docs = [did for did, b in by_doc.items() if len(b) < per_doc_cap]
    if underfilled_docs and terms:
        chunk_rows = db.execute(
            select(DocumentChunk, DocumentPage, Document)
            .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.project_id == project_id,
                Document.id.in_(underfilled_docs),
                Document.extraction_status == "ready",
            )
            .order_by(Document.id.asc(), DocumentChunk.chunk_index.asc())
        ).all()

        scored: list[tuple[int, DocumentChunk, DocumentPage, Document]] = []
        for chunk, page, doc in chunk_rows:
            if chunk.id in collected_ids or _is_boilerplate_chunk(chunk.content):
                continue
            haystack = unicodedata.normalize("NFKC", chunk.content).casefold()
            overlap = sum(1 for t in terms if t in haystack)
            if overlap > 0:
                scored.append((overlap, chunk, page, doc))

        scored.sort(key=lambda item: (-item[0], item[3].id, item[1].chunk_index))
        for overlap, chunk, page, doc in scored:
            doc_bucket = by_doc[doc.id]
            if len(doc_bucket) >= per_doc_cap:
                continue
            collected_ids.add(chunk.id)
            doc_bucket[chunk.id] = RetrievedPassage(
                chunk_id=chunk.id,
                document_id=doc.id,
                document_title=doc.title or doc.original_filename,
                original_filename=doc.original_filename or "",
                page_id=page.id,
                page_index=page.page_index,
                page_number=page.page_index + 1,
                content=chunk.content,
                score=float(overlap),
            )

    # Interleave per-document buckets round-robin so every matching paper retains representation
    result: list[RetrievedPassage] = []
    buckets = [list(by_doc[d.id].values()) for d in ready_docs if by_doc[d.id]]
    round_idx = 0
    while len(result) < limit and any(round_idx < len(b) for b in buckets):
        for b in buckets:
            if round_idx < len(b):
                result.append(b[round_idx])
                if len(result) >= limit:
                    break
        round_idx += 1

    record_retrieval_latency((time.monotonic() - t0) * 1000.0)
    return result[:limit]


def retrieve_summary_evidence(
    db: Session,
    project_id: str,
    document_id: str,
    *,
    limit: int = 10,
) -> list[RetrievedPassage]:
    """Select representative passages across a paper's sections/pages for summarization."""
    doc = db.get(Document, document_id)
    if doc is None or doc.project_id != project_id:
        raise AppError("document_not_found", f"Document '{document_id}' was not found.", 404)
    if doc.extraction_status != "ready":
        raise AppError(
            "document_not_ready",
            "Document text extraction must complete before generating a summary.",
            409,
        )

    rows = db.execute(
        select(DocumentChunk, DocumentPage)
        .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    if not rows:
        return []

    if len(rows) <= limit:
        selected = rows
    else:
        # Always include first 2 chunks (title/abstract/intro), last non-reference chunk, and evenly spaced middle chunks
        indices: list[int] = [0]
        if len(rows) > 1:
            indices.append(1)
        remaining = limit - len(indices) - 1
        step = max(1, (len(rows) - 3) // max(1, remaining))
        idx = 2
        while len(indices) < limit - 1 and idx < len(rows) - 1:
            indices.append(idx)
            idx += step
        if (len(rows) - 1) not in indices:
            indices.append(len(rows) - 1)
        selected = [rows[i] for i in sorted(set(indices))[:limit]]

    doc_title = doc.title or doc.original_filename
    return [
        RetrievedPassage(
            chunk_id=chunk.id,
            document_id=doc.id,
            document_title=doc_title,
            original_filename=doc.original_filename or "",
            page_id=page.id,
            page_index=page.page_index,
            page_number=page.page_index + 1,
            content=chunk.content,
            score=1.0,
        )
        for chunk, page in selected
    ]


def retrieve_structured_analysis_evidence(
    db: Session,
    project_id: str,
    document_id: str,
    *,
    limit: int = 6,
) -> list[RetrievedPassage]:
    """Select whole-paper section-aware passages (intro, method/objective, datasets/results, limitations), skipping reference noise."""
    t0 = time.monotonic()
    doc = db.get(Document, document_id)
    if doc is None or doc.project_id != project_id:
        raise AppError("document_not_found", f"Document '{document_id}' was not found.", 404)
    if doc.extraction_status != "ready":
        raise AppError(
            "document_not_ready",
            "Document text extraction must complete before generating structured analysis.",
            409,
        )

    rows = db.execute(
        select(DocumentChunk, DocumentPage)
        .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
    ).all()
    if not rows:
        return []

    clean_rows = [(c, p) for (c, p) in rows if not _is_boilerplate_chunk(c.content)]
    pool = clean_rows if clean_rows else rows
    if len(pool) <= limit:
        selected = pool
    else:
        chosen_indices: list[int] = [0]
        if len(pool) > 1 and ("abstract" in pool[1][0].content.casefold() or "introduction" in pool[1][0].content.casefold()):
            chosen_indices.append(1)

        section_buckets = (
            # Adaptation objective / methodology
            ("entropy", "consistency", "adapt", "objective", "method", "propose", "unsupervised"),
            # Parameters updated / normalization / modulation / architecture
            ("parameters", "affine", "normalization", "modulation", "statistics", "gamma", "beta", "batch"),
            # Datasets / distribution shifts / metrics / experimental tables / quantitative results
            ("dataset", "benchmark", "cifar", "imagenet", "pacs", "office", "mnist", "corruption", "accuracy", "error", "table", "metric"),
            # Limitations / failure cases / assumptions / conclusion
            ("limitation", "failure", "assume", "assumption", "drawback", "weakness", "collapse", "sensitive", "risk", "conclusion"),
        )
        for keywords in section_buckets:
            best_idx: int | None = None
            best_score = 0
            for idx, (chunk, _page) in enumerate(pool):
                if idx in chosen_indices:
                    continue
                low = chunk.content.casefold()
                score = sum(1 for kw in keywords if kw in low)
                if score > best_score:
                    best_score = score
                    best_idx = idx
            if best_idx is not None and best_score > 0 and len(chosen_indices) < limit:
                chosen_indices.append(best_idx)

        # Fill remaining slots evenly across the middle/later body of the paper
        if len(chosen_indices) < limit:
            step = max(1, len(pool) // max(1, limit))
            for idx in range(1, len(pool), step):
                if idx not in chosen_indices:
                    chosen_indices.append(idx)
                    if len(chosen_indices) >= limit:
                        break
        for idx in range(len(pool)):
            if len(chosen_indices) >= limit:
                break
            if idx not in chosen_indices:
                chosen_indices.append(idx)

        selected = [pool[i] for i in sorted(chosen_indices)[:limit]]

    doc_title = doc.title or doc.original_filename
    record_retrieval_latency((time.monotonic() - t0) * 1000.0)
    return [
        RetrievedPassage(
            chunk_id=chunk.id,
            document_id=doc.id,
            document_title=doc_title,
            original_filename=doc.original_filename or "",
            page_id=page.id,
            page_index=page.page_index,
            page_number=page.page_index + 1,
            content=chunk.content,
            score=1.0,
        )
        for chunk, page in selected
    ]
