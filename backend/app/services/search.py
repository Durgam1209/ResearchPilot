import json
import math
import re

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.document import ChunkEmbedding, Document, DocumentChunk, DocumentPage
from app.schemas.search import (
    MatchSource,
    ProjectSearchHit,
    ProjectSearchResponse,
    SearchMode,
    SearchSnippetPart,
)
from app.services.ai.base import AIProvider, AIProviderError
from app.services.ai.ollama import OllamaProvider
from app.services.projects import get_project_or_404

_TOKEN_RE = re.compile(r'"([^"]+)"|(\S+)')


def build_fts_query(raw_query: str) -> tuple[str | None, list[str]]:
    """Convert raw user search text into a safe FTS5 query string and plain search terms."""
    parts: list[str] = []
    terms: list[str] = []
    for match in _TOKEN_RE.finditer(raw_query.strip()):
        phrase = match.group(1)
        word = match.group(2)
        candidate = (phrase if phrase is not None else word or "").replace('"', " ").strip()
        if not candidate or not any(ch.isalnum() for ch in candidate):
            continue
        parts.append(f'"{candidate}"')
        terms.append(candidate)
    if not parts:
        return None, []
    return " ".join(parts), terms


def parse_snippet_parts(raw_snippet: str) -> tuple[str, list[SearchSnippetPart]]:
    """Parse sentinel-wrapped FTS5 snippets (\x02...\x03) into plain text and parts."""
    parts: list[SearchSnippetPart] = []
    idx = 0
    length = len(raw_snippet)
    while idx < length:
        start = raw_snippet.find("\x02", idx)
        if start == -1:
            tail = raw_snippet[idx:].replace("\x03", "")
            if tail:
                parts.append(SearchSnippetPart(text=tail, matched=False))
            break
        if start > idx:
            prefix = raw_snippet[idx:start].replace("\x03", "")
            if prefix:
                parts.append(SearchSnippetPart(text=prefix, matched=False))
        end = raw_snippet.find("\x03", start + 1)
        if end == -1:
            matched_text = raw_snippet[start + 1 :]
            if matched_text:
                parts.append(SearchSnippetPart(text=matched_text, matched=True))
            break
        matched_text = raw_snippet[start + 1 : end]
        if matched_text:
            parts.append(SearchSnippetPart(text=matched_text, matched=True))
        idx = end + 1

    plain = "".join(part.text for part in parts)
    return plain, parts


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _parse_authors(raw_authors: object) -> list[str]:
    if isinstance(raw_authors, str):
        try:
            parsed = json.loads(raw_authors)
            if isinstance(parsed, list):
                return [str(a) for a in parsed]
        except json.JSONDecodeError:
            return []
    elif isinstance(raw_authors, list):
        return [str(a) for a in raw_authors]
    return []


from collections import OrderedDict
import threading

_EMBED_QUERY_CACHE: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
_EMBED_CACHE_LOCK = threading.Lock()


def semantic_search_chunks(
    db: Session,
    settings: Settings,
    project_id: str,
    query: str,
    *,
    document_ids: list[str] | None = None,
    limit: int = 30,
    provider_override: AIProvider | None = None,
) -> list[tuple[DocumentChunk, DocumentPage, Document, float]]:
    """Score project-scoped chunk embeddings against the embedded query text with query-vector caching."""
    stmt = (
        select(ChunkEmbedding, DocumentChunk, DocumentPage, Document)
        .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
        .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            Document.project_id == project_id,
            Document.extraction_status == "ready",
        )
    )
    if document_ids:
        stmt = stmt.where(Document.id.in_(document_ids))
    rows = db.execute(stmt).all()
    if not rows:
        return []

    norm_query = query.strip()
    embed_model = settings.ollama_embed_model
    cache_key = (embed_model, norm_query)
    q_vec: list[float] | None = None
    if provider_override is None:
        with _EMBED_CACHE_LOCK:
            cached = _EMBED_QUERY_CACHE.get(cache_key)
            if cached is not None:
                _EMBED_QUERY_CACHE.move_to_end(cache_key)
                q_vec = cached

    if q_vec is None:
        provider = provider_override or OllamaProvider(settings)
        try:
            q_vecs = provider.embed([norm_query])
        except AIProviderError:
            return []
        if not q_vecs or not q_vecs[0]:
            return []
        q_vec = q_vecs[0]
        if provider_override is None:
            with _EMBED_CACHE_LOCK:
                _EMBED_QUERY_CACHE[cache_key] = q_vec
                if len(_EMBED_QUERY_CACHE) > 64:
                    _EMBED_QUERY_CACHE.popitem(last=False)

    scored: list[tuple[DocumentChunk, DocumentPage, Document, float]] = []
    for emb, chunk, page, doc in rows:
        sim = cosine_similarity(q_vec, emb.vector_json or [])
        if sim > 0.1:
            scored.append((chunk, page, doc, sim))

    scored.sort(key=lambda item: (-item[3], item[2].id, item[0].chunk_index))
    return scored[:limit]


def _fts_hits(
    db: Session,
    project_id: str,
    fts_query: str,
    *,
    limit: int,
    offset: int,
) -> tuple[int, list[ProjectSearchHit]]:
    total_row = db.execute(
        text(
            """
            SELECT COUNT(*)
            FROM document_chunks_fts fts
            JOIN document_chunks dc ON dc.id = fts.chunk_id
            JOIN document_pages dp ON dp.id = dc.page_id
            JOIN documents d ON d.id = dc.document_id
            WHERE document_chunks_fts MATCH :fts_query
              AND d.project_id = :project_id
              AND d.extraction_status = 'ready'
            """
        ),
        {"fts_query": fts_query, "project_id": project_id},
    ).scalar_one()

    rows = db.execute(
        text(
            """
            SELECT
                dc.id AS chunk_id,
                d.id AS document_id,
                COALESCE(d.title, d.original_filename) AS document_title,
                d.original_filename AS original_filename,
                d.authors_json AS authors_json,
                d.publication_year AS publication_year,
                dp.id AS page_id,
                dp.page_index AS page_index,
                snippet(document_chunks_fts, 3, char(2), char(3), '...', 28) AS raw_snippet,
                bm25(document_chunks_fts, 1.0, 0.5, 0.3) AS rank_score
            FROM document_chunks_fts fts
            JOIN document_chunks dc ON dc.id = fts.chunk_id
            JOIN document_pages dp ON dp.id = dc.page_id
            JOIN documents d ON d.id = dc.document_id
            WHERE document_chunks_fts MATCH :fts_query
              AND d.project_id = :project_id
              AND d.extraction_status = 'ready'
            ORDER BY rank_score ASC, d.id ASC, dp.page_index ASC, dc.chunk_index ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        {
            "fts_query": fts_query,
            "project_id": project_id,
            "limit": limit,
            "offset": offset,
        },
    ).all()

    items: list[ProjectSearchHit] = []
    for row in rows:
        plain_snippet, parts = parse_snippet_parts(row.raw_snippet or "")
        items.append(
            ProjectSearchHit(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                document_title=row.document_title,
                original_filename=row.original_filename,
                authors=_parse_authors(row.authors_json),
                publication_year=row.publication_year,
                page_id=row.page_id,
                page_index=row.page_index,
                page_number=row.page_index + 1,
                snippet=plain_snippet,
                snippet_parts=parts,
                score=round(max(0.0, -float(row.rank_score or 0.0)), 4),
                match_type="lexical",
            )
        )
    return int(total_row or 0), items


def search_project_literature(
    db: Session,
    project_id: str,
    query: str,
    *,
    limit: int = 20,
    offset: int = 0,
    mode: SearchMode = "lexical",
    settings: Settings | None = None,
    provider_override: AIProvider | None = None,
) -> ProjectSearchResponse:
    """Perform project-scoped lexical (FTS5) or hybrid (FTS5 + dense semantic) search."""
    get_project_or_404(db, project_id)
    cleaned_query = query.strip()
    if not cleaned_query:
        return ProjectSearchResponse(
            project_id=project_id,
            query="",
            mode=mode,
            total=0,
            limit=limit,
            offset=offset,
            items=[],
        )

    fts_query, _ = build_fts_query(cleaned_query)
    if mode == "lexical":
        if fts_query is None:
            return ProjectSearchResponse(
                project_id=project_id,
                query=cleaned_query,
                mode="lexical",
                total=0,
                limit=limit,
                offset=offset,
                items=[],
            )
        total, items = _fts_hits(db, project_id, fts_query, limit=limit, offset=offset)
        return ProjectSearchResponse(
            project_id=project_id,
            query=cleaned_query,
            mode="lexical",
            total=total,
            limit=limit,
            offset=offset,
            items=items,
        )

    # Hybrid RRF fusion of FTS5 lexical ranks + cosine semantic similarity
    lexical_hits: list[ProjectSearchHit] = []
    if fts_query is not None:
        _, lexical_hits = _fts_hits(db, project_id, fts_query, limit=max(60, limit * 3), offset=0)

    semantic_hits = (
        semantic_search_chunks(
            db,
            settings,
            project_id,
            cleaned_query,
            limit=max(40, limit * 2),
            provider_override=provider_override,
        )
        if settings is not None
        else []
    )

    if not semantic_hits:
        total, items = (
            _fts_hits(db, project_id, fts_query, limit=limit, offset=offset)
            if fts_query is not None
            else (0, [])
        )
        return ProjectSearchResponse(
            project_id=project_id,
            query=cleaned_query,
            mode="hybrid",
            total=total,
            limit=limit,
            offset=offset,
            items=items,
        )

    rrf_scores: dict[str, float] = {}
    hit_map: dict[str, ProjectSearchHit] = {}
    seen_lex: set[str] = set()
    seen_sem: set[str] = set()

    for rank, hit in enumerate(lexical_hits, start=1):
        rrf_scores[hit.chunk_id] = rrf_scores.get(hit.chunk_id, 0.0) + 1.0 / (60.0 + rank)
        hit_map[hit.chunk_id] = hit
        seen_lex.add(hit.chunk_id)

    for rank, (chunk, page, doc, _sim) in enumerate(semantic_hits, start=1):
        rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (60.0 + rank)
        seen_sem.add(chunk.id)
        if chunk.id not in hit_map:
            excerpt = " ".join(chunk.content.split())
            if len(excerpt) > 220:
                excerpt = excerpt[:217].rstrip() + "..."
            hit_map[chunk.id] = ProjectSearchHit(
                chunk_id=chunk.id,
                document_id=doc.id,
                document_title=doc.title or doc.original_filename,
                original_filename=doc.original_filename,
                authors=[str(a) for a in (doc.authors_json or [])],
                publication_year=doc.publication_year,
                page_id=page.id,
                page_index=page.page_index,
                page_number=page.page_index + 1,
                snippet=excerpt,
                snippet_parts=[SearchSnippetPart(text=excerpt, matched=False)],
                score=0.0,
                match_type="semantic",
            )

    fused: list[ProjectSearchHit] = []
    for chunk_id, rrf in sorted(rrf_scores.items(), key=lambda kv: -kv[1]):
        item = hit_map[chunk_id]
        mtype: MatchSource = (
            "hybrid"
            if (chunk_id in seen_lex and chunk_id in seen_sem)
            else ("semantic" if chunk_id in seen_sem else "lexical")
        )
        fused.append(item.model_copy(update={"score": round(rrf, 5), "match_type": mtype}))

    paged = fused[offset : offset + limit]
    return ProjectSearchResponse(
        project_id=project_id,
        query=cleaned_query,
        mode="hybrid",
        total=len(fused),
        limit=limit,
        offset=offset,
        items=paged,
    )
