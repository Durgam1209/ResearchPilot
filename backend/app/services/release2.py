from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.document import Document
from app.models.project import Project
from app.models.research_intelligence import (
    PaperAnalysis,
    PaperComparison,
    ResearchCandidate,
)
from app.schemas.project import ProjectResponse
from app.schemas.release2 import (
    AnalysisFieldKey,
    CandidateKind,
    ComparisonCell,
    ComparisonDimensionRow,
    ComparisonRequest,
    DiscoverInsightsRequest,
    EvidenceReference,
    PaperAnalysisRequest,
    PaperAnalysisResponse,
    PaperComparisonResponse,
    ResearchCandidateResponse,
    ResearchCandidateUpdate,
    StructuredFieldValue,
)
from app.services.ai.factory import get_ai_provider
from app.services.documents import get_document_or_404
from app.services.projects import get_project_or_404
from app.services.retrieval import (
    RetrievedPassage,
    retrieve_structured_analysis_evidence,
    retrieve_summary_evidence,
    validate_project_document_scope,
)

ANALYSIS_PROMPT_VERSION = "r2-paper-analysis-v2"

ANALYSIS_FIELDS: tuple[tuple[AnalysisFieldKey, str], ...] = (
    ("objective", "Research Objective"),
    ("methodology", "Proposed Methodology"),
    ("adaptation_objective", "Adaptation Objective"),
    ("parameters_updated", "Parameters Updated"),
    ("model", "Model Architecture"),
    ("procedure", "Training & Test-Time Procedure"),
    ("dataset", "Datasets & Distribution Shifts"),
    ("metrics", "Evaluation Metrics"),
    ("results", "Quantitative Experimental Results"),
    ("reported_benefits", "Reported Benefits"),
    ("limitations", "Explicit Limitations"),
    ("failure_cases_and_assumptions", "Failure Cases & Assumptions"),
    ("future_work", "Future Work"),
)

COMPARISON_DIMENSIONS: tuple[tuple[AnalysisFieldKey, str], ...] = ANALYSIS_FIELDS[:12]

_UNKNOWN_MARKERS = {
    "",
    "none",
    "null",
    "n/a",
    "na",
    "unknown",
    "not identified",
    "not mentioned",
    "not specified",
    "not reported",
    "not established by the retrieved evidence",
    "not established by the retrieved evidence.",
    "unavailable",
}

_METADATA_NOISE_PATTERNS = (
    "corresponding author",
    "intern at",
    "internship",
    "university",
    "institute",
    "@gmail.com",
    "published as a conference paper",
    "preprint",
    "acknowledgement",
    "grant no",
)

ANALYSIS_SYSTEM_PROMPT = (
    "You are ResearchPilot, an evidence-grounded academic research extractor. "
    "Extract concise facts ONLY for this paper from its passages. "
    "Return ONLY a JSON object with keys: "
    '"objective", "methodology", "adaptation_objective", "parameters_updated", "model", '
    '"procedure", "dataset", "metrics", "results", "reported_benefits", '
    '"limitations", "failure_cases_and_assumptions", "future_work". '
    'Each key MUST map to an object {"value": string_or_null, "cited_ids": ["P1"]}, NEVER a plain string. '
    'Format example: {"objective": {"value": "<14-word fact supported by P1>", "cited_ids": ["P1"]}, '
    '"limitations": {"value": null, "cited_ids": []}}. '
    "Distinguish proposed method from cited baselines; never fabricate numbers; never use author footnotes as limitations; set null+[] if absent."
)

DISCOVER_SYSTEM_PROMPT = (
    "You are ResearchPilot, an evidence-grounded research synthesis assistant. "
    "Using ONLY the provided paper passages, propose 1 concise item per category: "
    "(1) contradictions across at least TWO distinct papers, "
    "(2) candidate research gaps grounded in stated limitations/future work, "
    "(3) candidate research questions, and (4) candidate hypotheses. "
    "Keep each title under 10 words and description/rationale to one short sentence. "
    'Every item MUST include non-empty cited_ids like ["P1", "P2"]. Contradictions MUST cite at least two different papers. '
    "Respond strictly as a JSON object with keys: "
    '"contradictions", "gaps", "research_questions", "hypotheses". '
    'Each key maps to an array of {"title": string, "description": string, "rationale": string, "cited_ids": ["P1", "P2"]}.'
)


def _excerpt(text: str, limit: int = 260) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 3].rstrip() + "..."


def _is_unknown_value(val: object) -> bool:
    if not isinstance(val, str):
        return True
    cleaned = val.strip().rstrip(".").lower()
    return cleaned in _UNKNOWN_MARKERS or val.strip().lower() in _UNKNOWN_MARKERS


def is_metadata_noise_claim(
    key: str,
    val: object,
    citations: list[Any],
) -> bool:
    """Reject extracted values/limitations that merely echo author/affiliation/reference metadata."""
    if not isinstance(val, str):
        return True
    low = val.strip().lower()
    if any(pat in low for pat in _METADATA_NOISE_PATTERNS):
        if key in {"limitations", "failure_cases_and_assumptions", "results", "dataset", "metrics"}:
            return True
    if citations:
        combined_excerpts = " ".join(
            str(getattr(c, "quoted_excerpt", "") or (c.get("quoted_excerpt", "") if isinstance(c, dict) else "")).lower()
            for c in citations
        )
        if key in {"limitations", "failure_cases_and_assumptions"} and "corresponding author" in combined_excerpts and not any(
            w in combined_excerpts for w in ("limitation", "fail", "assume", "drawback", "weakness", "sensitive", "overhead", "collapse")
        ):
            return True
    return False


def _build_passage_prompt(
    header: str,
    passages: list[RetrievedPassage],
    *,
    max_chars_per_passage: int = 680,
) -> tuple[str, dict[str, RetrievedPassage]]:
    key_map: dict[str, RetrievedPassage] = {}
    blocks: list[str] = []
    for idx, passage in enumerate(passages, start=1):
        key = f"P{idx}"
        key_map[key] = passage
        key_map[passage.chunk_id] = passage
        snippet = _excerpt(passage.content, limit=max_chars_per_passage)
        blocks.append(
            f"[{key}] Paper: {passage.document_title} (doc={passage.document_id[:8]}) | Page {passage.page_number}\n{snippet}"
        )
    return f"{header}\n\nEvidence passages:\n\n" + "\n\n---\n\n".join(blocks), key_map


def _resolve_citations(
    raw_ids: object,
    key_map: dict[str, RetrievedPassage],
    *,
    required_doc_id: str | None = None,
) -> list[EvidenceReference]:
    if not isinstance(raw_ids, list):
        return []
    refs: list[EvidenceReference] = []
    seen: set[str] = set()
    for item in raw_ids:
        raw_str = str(item).strip().strip("[]") if item is not None else ""
        if not raw_str:
            continue
        passage = key_map.get(raw_str)
        if passage is None:
            import re as _re
            m = _re.match(r"^(?:P)?(\d+)\b", raw_str, _re.IGNORECASE)
            if m:
                passage = key_map.get(f"P{m.group(1)}")
        if passage is None:
            continue
        if required_doc_id is not None and passage.document_id != required_doc_id:
            continue
        if passage.chunk_id in seen:
            continue
        seen.add(passage.chunk_id)
        refs.append(
            EvidenceReference(
                chunk_id=passage.chunk_id,
                document_id=passage.document_id,
                document_title=passage.document_title,
                original_filename=passage.original_filename,
                page_index=passage.page_index,
                page_number=passage.page_number,
                quoted_excerpt=_excerpt(passage.content),
            )
        )
    return refs


def _serialize_analysis(record: PaperAnalysis, document_title: str) -> PaperAnalysisResponse:
    raw_fields = record.fields_json or {}
    fields: list[StructuredFieldValue] = []
    for key, label in ANALYSIS_FIELDS:
        entry = raw_fields.get(key) if isinstance(raw_fields, dict) else None
        if isinstance(entry, dict) and entry.get("status") == "identified" and entry.get("value"):
            citations = [
                EvidenceReference.model_validate(c)
                for c in (entry.get("citations") or [])
                if isinstance(c, dict)
            ]
            if citations:
                fields.append(
                    StructuredFieldValue(
                        field=key,
                        label=label,
                        value=str(entry["value"]),
                        status="identified",
                        citations=citations,
                    )
                )
                continue
        fields.append(
            StructuredFieldValue(
                field=key,
                label=label,
                value=None,
                status="not_identified",
                citations=[],
            )
        )

    return PaperAnalysisResponse(
        id=record.id,
        project_id=record.project_id,
        document_id=record.document_id,
        document_title=document_title,
        is_provisional=True,
        provider=record.provider,
        model=record.model,
        prompt_version=record.prompt_version,
        fields=fields,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def get_document_analysis(db: Session, document_id: str) -> PaperAnalysisResponse | None:
    doc = get_document_or_404(db, document_id)
    record = db.scalar(select(PaperAnalysis).where(PaperAnalysis.document_id == doc.id))
    if record is None:
        return None
    return _serialize_analysis(record, doc.title or doc.original_filename)


def analyze_document(
    db: Session,
    settings: Settings,
    document_id: str,
    payload: PaperAnalysisRequest,
) -> PaperAnalysisResponse:
    doc = get_document_or_404(db, document_id)
    doc_title = doc.title or doc.original_filename

    existing = db.scalar(select(PaperAnalysis).where(PaperAnalysis.document_id == doc.id))
    if (
        existing is not None
        and existing.prompt_version == ANALYSIS_PROMPT_VERSION
        and not payload.refresh
    ):
        return _serialize_analysis(existing, doc_title)

    passages = retrieve_structured_analysis_evidence(db, doc.project_id, doc.id, limit=6)
    if not passages:
        raise AppError(
            "insufficient_text",
            "This document has no extracted text chunks available for analysis.",
            409,
        )

    provider = get_ai_provider(settings, payload.provider)
    model_name = (payload.model or "").strip() or None
    prompt, key_map = _build_passage_prompt(
        f"Extract dimensions ONLY for '{doc_title}' ({doc.original_filename}).",
        passages,
        max_chars_per_passage=360,
    )
    raw = provider.generate_structured(
        prompt,
        system_prompt=ANALYSIS_SYSTEM_PROMPT,
        model=model_name,
    )

    normalized_fields: dict[str, Any] = {}
    for key, _label in ANALYSIS_FIELDS:
        item = raw.get(key)
        val = item.get("value") if isinstance(item, dict) else None
        cited_raw = (item.get("cited_ids") or item.get("citations")) if isinstance(item, dict) else None
        citations = _resolve_citations(cited_raw, key_map, required_doc_id=doc.id)

        if _is_unknown_value(val) or not citations or is_metadata_noise_claim(key, val, citations):
            normalized_fields[key] = {
                "value": None,
                "status": "not_identified",
                "citations": [],
            }
        else:
            normalized_fields[key] = {
                "value": str(val).strip(),
                "status": "identified",
                "citations": [c.model_dump() for c in citations],
            }

    used_model = model_name or getattr(provider, "default_model", None) or "unknown"
    now = utc_now()
    if existing is None:
        existing = PaperAnalysis(
            project_id=doc.project_id,
            document_id=doc.id,
            fields_json=normalized_fields,
            provider=provider.provider_name,
            model=used_model,
            prompt_version=ANALYSIS_PROMPT_VERSION,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.fields_json = normalized_fields
        existing.provider = provider.provider_name
        existing.model = used_model
        existing.prompt_version = ANALYSIS_PROMPT_VERSION
        existing.updated_at = now

    db.commit()
    db.refresh(existing)
    return _serialize_analysis(existing, doc_title)


def _serialize_comparison(
    record: PaperComparison,
    title_by_doc: dict[str, str],
) -> PaperComparisonResponse:
    dimensions = [
        ComparisonDimensionRow.model_validate(row) for row in (record.matrix_json or [])
    ]
    doc_ids = [str(d) for d in (record.document_ids_json or [])]
    return PaperComparisonResponse(
        id=record.id,
        project_id=record.project_id,
        title=record.title,
        document_ids=doc_ids,
        document_titles=[title_by_doc.get(d, d) for d in doc_ids],
        dimensions=dimensions,
        is_provisional=True,
        created_at=record.created_at,
    )


def compare_papers(
    db: Session,
    settings: Settings,
    project_id: str,
    payload: ComparisonRequest,
) -> PaperComparisonResponse:
    unique_ids = list(dict.fromkeys(payload.document_ids))
    if len(unique_ids) < 2:
        raise AppError("insufficient_papers", "Select at least two distinct papers to compare.", 400)

    docs = validate_project_document_scope(db, project_id, unique_ids)
    not_ready = [d.title or d.original_filename for d in docs if d.extraction_status != "ready"]
    if not_ready:
        raise AppError(
            "documents_not_ready",
            f"All selected papers must finish extraction first: {', '.join(not_ready)}.",
            409,
        )

    from app.schemas.agents import AgentRunCreateRequest
    from app.services.agents.orchestrator import ResearchOrchestrator

    provider = get_ai_provider(settings, payload.provider)
    comp_title = (payload.title or "").strip() or f"Comparison ({len(unique_ids)} papers)"
    run_detail = ResearchOrchestrator(db, settings).execute_workflow(
        project_id,
        AgentRunCreateRequest(
            workflow_type="paper_comparison",
            request_text=f"Compare {len(unique_ids)} selected papers",
            document_ids=unique_ids,
            provider=payload.provider,
            model=payload.model,
            refresh_analysis=payload.refresh,
        ),
        provider_override=provider,
        extra_scope={"title": comp_title, "llm_synthesis": False},
        raise_on_failure=True,
    )
    comp_id = (run_detail.result or {}).get("comparison_id")
    record = db.get(PaperComparison, str(comp_id)) if comp_id else None
    if record is None:
        raise AppError("comparison_failed", run_detail.error_message or "Comparison workflow failed.", 500)
    return _serialize_comparison(record, {d.id: d.title or d.original_filename for d in docs})


def list_comparisons(db: Session, project_id: str) -> list[PaperComparisonResponse]:
    get_project_or_404(db, project_id)
    records = list(
        db.scalars(
            select(PaperComparison)
            .where(PaperComparison.project_id == project_id)
            .order_by(PaperComparison.created_at.desc())
        )
    )
    docs = list(db.scalars(select(Document).where(Document.project_id == project_id)))
    title_map = {d.id: d.title or d.original_filename for d in docs}
    return [_serialize_comparison(r, title_map) for r in records]


def delete_comparison(db: Session, comparison_id: str) -> None:
    record = db.get(PaperComparison, comparison_id)
    if record is None:
        raise AppError("comparison_not_found", f"Comparison '{comparison_id}' was not found.", 404)
    db.delete(record)
    db.commit()


def _serialize_candidate(record: ResearchCandidate) -> ResearchCandidateResponse:
    citations = [
        EvidenceReference.model_validate(c)
        for c in (record.citations_json or [])
        if isinstance(c, dict)
    ]
    return ResearchCandidateResponse(
        id=record.id,
        project_id=record.project_id,
        kind=record.kind,  # type: ignore[arg-type]
        title=record.title,
        description=record.description,
        rationale=record.rationale,
        document_ids=[str(d) for d in (record.document_ids_json or [])],
        citations=citations,
        status=record.status,  # type: ignore[arg-type]
        reviewer_note=record.reviewer_note,
        is_provisional=True,
        provider=record.provider,
        model=record.model,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def list_candidates(
    db: Session,
    project_id: str,
    *,
    kind: str | None = None,
    status_filter: str | None = None,
) -> list[ResearchCandidateResponse]:
    get_project_or_404(db, project_id)
    stmt = select(ResearchCandidate).where(ResearchCandidate.project_id == project_id)
    if kind and kind != "all":
        stmt = stmt.where(ResearchCandidate.kind == kind)
    if status_filter and status_filter != "all":
        stmt = stmt.where(ResearchCandidate.status == status_filter)
    rows = list(db.scalars(stmt.order_by(ResearchCandidate.updated_at.desc())))
    return [_serialize_candidate(r) for r in rows]


def discover_insights(
    db: Session,
    settings: Settings,
    project_id: str,
    payload: DiscoverInsightsRequest,
) -> list[ResearchCandidateResponse]:
    docs = validate_project_document_scope(
        db, project_id, payload.document_ids if payload.document_ids else None
    )
    ready_docs = [d for d in docs if d.extraction_status == "ready"]
    if not ready_docs:
        raise AppError(
            "no_ready_papers",
            "At least one extracted paper is required before discovering gaps or research questions.",
            409,
        )

    from app.schemas.agents import AgentRunCreateRequest
    from app.services.agents.orchestrator import ResearchOrchestrator

    provider = get_ai_provider(settings, payload.provider)
    run_detail = ResearchOrchestrator(db, settings).execute_workflow(
        project_id,
        AgentRunCreateRequest(
            workflow_type="research_gap_discovery",
            request_text="Discover contradictions, research gaps, questions, and hypotheses",
            document_ids=[d.id for d in ready_docs],
            provider=payload.provider,
            model=payload.model,
        ),
        provider_override=provider,
        raise_on_failure=True,
    )
    cand_ids = [str(cid) for cid in ((run_detail.result or {}).get("candidate_ids") or [])]
    if not cand_ids:
        return []
    records = list(
        db.scalars(
            select(ResearchCandidate).where(ResearchCandidate.id.in_(cand_ids))
        )
    )
    by_id = {r.id: r for r in records}
    return [_serialize_candidate(by_id[cid]) for cid in cand_ids if cid in by_id]


def update_candidate(
    db: Session,
    candidate_id: str,
    payload: ResearchCandidateUpdate,
) -> ResearchCandidateResponse:
    record = db.get(ResearchCandidate, candidate_id)
    if record is None:
        raise AppError("candidate_not_found", f"Insight candidate '{candidate_id}' was not found.", 404)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is not None or field == "reviewer_note":
            setattr(record, field, value)
    if updates:
        record.updated_at = utc_now()
        db.commit()
        db.refresh(record)
    return _serialize_candidate(record)


def delete_candidate(db: Session, candidate_id: str) -> None:
    record = db.get(ResearchCandidate, candidate_id)
    if record is None:
        raise AppError("candidate_not_found", f"Insight candidate '{candidate_id}' was not found.", 404)
    db.delete(record)
    db.commit()


def promote_candidate_to_question(db: Session, candidate_id: str) -> ProjectResponse:
    record = db.get(ResearchCandidate, candidate_id)
    if record is None:
        raise AppError("candidate_not_found", f"Insight candidate '{candidate_id}' was not found.", 404)
    project = db.get(Project, record.project_id)
    if project is None:
        raise AppError("project_not_found", "Owning project was not found.", 404)

    question_text = record.title.strip()
    existing = list(project.research_questions or [])
    if question_text and question_text not in existing:
        existing.append(question_text)
        project.research_questions = existing
        project.updated_at = utc_now()

    record.status = "accepted"
    record.updated_at = utc_now()
    db.commit()
    db.refresh(project)
    return ProjectResponse.model_validate(project)
