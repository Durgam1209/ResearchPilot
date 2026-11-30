from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.conversation import Conversation, Message, MessageCitation
from app.models.document import Document, DocumentChunk, DocumentPage
from app.schemas.intelligence import (
    AskQuestionRequest,
    AskQuestionResponse,
    CitationResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationScope,
    ConversationSummaryResponse,
    MessageResponse,
    MessageStructuredData,
    PaperSummaryRequest,
    PaperSummaryResponse,
    SummaryCitation,
)
from app.services.ai.factory import get_ai_provider
from app.services.documents import get_document_or_404
from app.services.projects import get_project_or_404
from app.services.retrieval import (
    RetrievedPassage,
    retrieve_evidence,
    retrieve_summary_evidence,
    validate_project_document_scope,
)

QA_SYSTEM_PROMPT = (
    "You are ResearchPilot, an evidence-grounded academic research assistant. "
    "Answer ONLY using the provided evidence passages. "
    "Never invent facts, page numbers, or citation IDs. "
    "Distinguish direct evidence from interpretation, and clearly state when evidence is incomplete or conflicting. "
    "Respond strictly as a JSON object with keys: "
    '"answer" (string), '
    '"direct_evidence" (array of concise factual bullet strings directly supported by passages), '
    '"interpretation" (string or null summarizing synthesis across passages), '
    '"limitations" (string or null noting gaps, caveats, or missing evidence), '
    '"cited_ids" (array of passage keys such as ["P1", "P2"] that support your claims).'
)

SUMMARY_SYSTEM_PROMPT = (
    "You are ResearchPilot, an evidence-grounded academic research assistant. "
    "Summarize the paper ONLY using the provided evidence passages. "
    "If methodology or limitations are not present in the passages, state that clearly instead of guessing. "
    "Respond strictly as a JSON object with keys: "
    '"overview" (string), '
    '"key_findings" (array of strings), '
    '"methodology" (string), '
    '"limitations" (string), '
    '"cited_ids" (array of passage keys such as ["P1", "P3"]).'
)


def _format_evidence_prompt(question: str, passages: list[RetrievedPassage]) -> tuple[str, dict[str, RetrievedPassage]]:
    key_map: dict[str, RetrievedPassage] = {}
    blocks: list[str] = []
    for idx, passage in enumerate(passages, start=1):
        key = f"P{idx}"
        key_map[key] = passage
        key_map[passage.chunk_id] = passage
        snippet = " ".join(passage.content.split())
        if len(snippet) > 750:
            snippet = snippet[:747].rstrip() + "..."
        blocks.append(
            f"[{key}] Paper: {passage.document_title} | Page {passage.page_number}\n{snippet}"
        )

    prompt = (
        f"Research question:\n{question}\n\n"
        f"Retrieved evidence passages:\n\n" + "\n\n---\n\n".join(blocks)
    )
    return prompt, key_map


def _validate_cited_passages(
    raw_cited: object,
    key_map: dict[str, RetrievedPassage],
) -> list[RetrievedPassage]:
    """Resolve model-returned citation keys strictly against the retrieved evidence set."""
    if not isinstance(raw_cited, list):
        return []
    resolved: list[RetrievedPassage] = []
    seen_chunks: set[str] = set()
    for item in raw_cited:
        if not isinstance(item, str):
            continue
        cleaned = item.strip().strip("[]")
        passage = key_map.get(cleaned)
        if passage is not None and passage.chunk_id not in seen_chunks:
            seen_chunks.add(passage.chunk_id)
            resolved.append(passage)
    return resolved


def _excerpt_for(content: str, limit: int = 320) -> str:
    compact = " ".join(content.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def _parse_scope(raw_scope: dict[str, Any] | None) -> ConversationScope:
    data = raw_scope or {}
    mode = data.get("mode", "all_papers")
    if mode not in {"all_papers", "selected_papers", "single_paper"}:
        mode = "all_papers"
    doc_ids = data.get("document_ids", [])
    if not isinstance(doc_ids, list):
        doc_ids = []
    return ConversationScope(mode=mode, document_ids=[str(d) for d in doc_ids])


def _serialize_messages(
    db: Session,
    project_id: str,
    messages: list[Message],
) -> list[MessageResponse]:
    if not messages:
        return []

    msg_ids = [m.id for m in messages]
    rows = db.execute(
        select(MessageCitation, DocumentChunk, DocumentPage, Document)
        .join(DocumentChunk, DocumentChunk.id == MessageCitation.chunk_id)
        .join(DocumentPage, DocumentPage.id == DocumentChunk.page_id)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            MessageCitation.message_id.in_(msg_ids),
            Document.project_id == project_id,
        )
        .order_by(MessageCitation.created_at.asc())
    ).all()

    citations_by_msg: dict[str, list[CitationResponse]] = {}
    for citation, chunk, page, doc in rows:
        citations_by_msg.setdefault(citation.message_id, []).append(
            CitationResponse(
                id=citation.id,
                chunk_id=chunk.id,
                document_id=doc.id,
                document_title=doc.title or doc.original_filename,
                page_index=page.page_index,
                page_number=page.page_index + 1,
                citation_label=citation.citation_label,
                quoted_excerpt=citation.quoted_excerpt or _excerpt_for(chunk.content),
            )
        )

    output: list[MessageResponse] = []
    for msg in messages:
        structured = None
        if isinstance(msg.structured_json, dict):
            try:
                structured = MessageStructuredData.model_validate(msg.structured_json)
            except Exception:
                structured = None
        output.append(
            MessageResponse(
                id=msg.id,
                conversation_id=msg.conversation_id,
                role=msg.role,  # type: ignore[arg-type]
                content=msg.content,
                structured=structured,
                provider=msg.provider,
                model=msg.model,
                citations=citations_by_msg.get(msg.id, []),
                created_at=msg.created_at,
            )
        )
    return output


def list_conversations(db: Session, project_id: str) -> list[ConversationSummaryResponse]:
    get_project_or_404(db, project_id)
    convs = list(
        db.scalars(
            select(Conversation)
            .where(Conversation.project_id == project_id)
            .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
        )
    )
    if not convs:
        return []

    counts_rows = db.execute(
        select(Message.conversation_id, func.count(Message.id))
        .where(Message.conversation_id.in_([c.id for c in convs]))
        .group_by(Message.conversation_id)
    ).all()
    counts = {cid: int(cnt) for cid, cnt in counts_rows}

    return [
        ConversationSummaryResponse(
            id=c.id,
            project_id=c.project_id,
            title=c.title,
            scope=_parse_scope(c.scope_json),
            message_count=counts.get(c.id, 0),
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in convs
    ]


def create_conversation(
    db: Session,
    project_id: str,
    payload: ConversationCreate,
) -> ConversationDetailResponse:
    get_project_or_404(db, project_id)
    doc_ids = list(dict.fromkeys(payload.document_ids))
    if payload.mode in {"selected_papers", "single_paper"}:
        if not doc_ids:
            raise AppError(
                "empty_document_scope",
                "Select at least one paper for this conversation scope.",
                400,
            )
        validate_project_document_scope(db, project_id, doc_ids)
    elif doc_ids:
        validate_project_document_scope(db, project_id, doc_ids)

    default_title = payload.title or (
        "Single-paper Q&A"
        if payload.mode == "single_paper"
        else "Literature synthesis"
    )
    now = utc_now()
    conv = Conversation(
        project_id=project_id,
        title=default_title,
        scope_json={"mode": payload.mode, "document_ids": doc_ids},
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationDetailResponse(
        id=conv.id,
        project_id=conv.project_id,
        title=conv.title,
        scope=_parse_scope(conv.scope_json),
        messages=[],
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def get_conversation_or_404(db: Session, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise AppError("conversation_not_found", f"Conversation '{conversation_id}' was not found.", 404)
    return conv


def get_conversation_detail(db: Session, conversation_id: str) -> ConversationDetailResponse:
    conv = get_conversation_or_404(db, conversation_id)
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc())
        )
    )
    return ConversationDetailResponse(
        id=conv.id,
        project_id=conv.project_id,
        title=conv.title,
        scope=_parse_scope(conv.scope_json),
        messages=_serialize_messages(db, conv.project_id, messages),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def delete_conversation(db: Session, conversation_id: str) -> None:
    conv = get_conversation_or_404(db, conversation_id)
    db.delete(conv)
    db.commit()


def ask_in_conversation(
    db: Session,
    settings: Settings,
    conversation_id: str,
    payload: AskQuestionRequest,
) -> AskQuestionResponse:
    conv = get_conversation_or_404(db, conversation_id)
    scope = _parse_scope(conv.scope_json)
    scoped_doc_ids = scope.document_ids if scope.mode != "all_papers" else []
    ready_docs = validate_project_document_scope(db, conv.project_id, scoped_doc_ids or None)
    ready_docs = [d for d in ready_docs if d.extraction_status == "ready"]

    now = utc_now()
    if not ready_docs or not retrieve_evidence(
        db,
        conv.project_id,
        payload.content,
        document_ids=scoped_doc_ids or None,
        limit=1,
    ):
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=payload.content,
            created_at=now,
        )
        assistant_msg = Message(
            conversation_id=conv.id,
            role="assistant",
            content=(
                "Insufficient evidence: no matching extracted passages were found in the selected "
                "papers for this question. Verify that your PDFs finished extraction or try "
                "rephrasing with terms present in the documents."
            ),
            structured_json=MessageStructuredData(
                status="insufficient_evidence",
                direct_evidence=[],
                interpretation=None,
                limitations="No relevant passages were retrieved from ready papers in this scope.",
            ).model_dump(),
            created_at=utc_now(),
        )
        db.add(user_msg)
        db.add(assistant_msg)
        if conv.title in {"Literature synthesis", "Single-paper Q&A"}:
            conv.title = payload.content[:80]
        conv.updated_at = utc_now()
        db.commit()
        serialized = _serialize_messages(db, conv.project_id, [user_msg, assistant_msg])
        return AskQuestionResponse(
            conversation_id=conv.id,
            user_message=serialized[0],
            assistant_message=serialized[1],
        )

    from app.schemas.agents import AgentRunCreateRequest
    from app.services.agents.orchestrator import ResearchOrchestrator

    provider = get_ai_provider(settings, payload.provider)
    model_name = (payload.model or "").strip() or None
    wf_type = "single_paper_qa" if (scope.mode == "single_paper" or len(ready_docs) == 1) else "multi_paper_synthesis"
    orchestrator = ResearchOrchestrator(db, settings)
    run_detail = orchestrator.execute_workflow(
        conv.project_id,
        AgentRunCreateRequest(
            workflow_type=wf_type,  # type: ignore[arg-type]
            request_text=payload.content,
            document_ids=scoped_doc_ids,
            provider=payload.provider,
            model=model_name,
        ),
        provider_override=provider,
        extra_scope={"conversation_id": conv.id},
        raise_on_failure=True,
    )

    result_data = run_detail.result or {}
    answer_text = str(result_data.get("answer") or "").strip() or (
        "The model did not provide a direct answer from the retrieved passages."
    )
    direct_evidence = [
        str(item).strip()
        for item in (result_data.get("direct_evidence") or [])
        if str(item).strip()
    ]
    interpretation = (
        str(result_data["interpretation"]).strip()
        if result_data.get("interpretation")
        else None
    )
    limitations = (
        str(result_data["limitations"]).strip()
        if result_data.get("limitations")
        else None
    )
    raw_evidence = [e for e in (result_data.get("evidence") or []) if isinstance(e, dict)]
    if not raw_evidence:
        limitations = (
            (limitations + " ") if limitations else ""
        ) + "No specific passage citation IDs were validated from the model output; verify against retrieved passages."

    used_model = model_name or getattr(provider, "default_model", None)

    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=payload.content,
        created_at=now,
    )
    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer_text,
        structured_json=MessageStructuredData(
            status="grounded",
            direct_evidence=direct_evidence,
            interpretation=interpretation,
            limitations=limitations,
        ).model_dump(),
        provider=provider.provider_name,
        model=used_model,
        created_at=utc_now(),
    )
    db.add(user_msg)
    db.add(assistant_msg)
    db.flush()

    for idx, ev in enumerate(raw_evidence, start=1):
        db.add(
            MessageCitation(
                message_id=assistant_msg.id,
                chunk_id=str(ev["chunk_id"]),
                citation_label=f"[{idx}]",
                quoted_excerpt=_excerpt_for(str(ev.get("quoted_excerpt") or "")),
                created_at=utc_now(),
            )
        )

    if conv.title in {"Literature synthesis", "Single-paper Q&A"}:
        conv.title = payload.content[:80]
    conv.updated_at = utc_now()
    db.commit()

    serialized = _serialize_messages(db, conv.project_id, [user_msg, assistant_msg])
    return AskQuestionResponse(
        conversation_id=conv.id,
        user_message=serialized[0],
        assistant_message=serialized[1],
    )


def summarize_document(
    db: Session,
    settings: Settings,
    document_id: str,
    payload: PaperSummaryRequest,
) -> PaperSummaryResponse:
    doc = get_document_or_404(db, document_id)
    passages = retrieve_summary_evidence(db, doc.project_id, doc.id, limit=5)
    if not passages:
        raise AppError(
            "insufficient_text",
            "This paper has no extracted text chunks available to summarize.",
            409,
        )

    provider = get_ai_provider(settings, payload.provider)
    model_name = (payload.model or "").strip() or None
    prompt, key_map = _format_evidence_prompt(
        f"Summarize the paper '{doc.title or doc.original_filename}'.", passages
    )
    raw_result = provider.generate_structured(
        prompt,
        system_prompt=SUMMARY_SYSTEM_PROMPT,
        model=model_name,
    )

    overview = str(raw_result.get("overview") or "").strip() or "No overview generated."
    raw_findings = raw_result.get("key_findings")
    key_findings = (
        [str(item).strip() for item in raw_findings if str(item).strip()]
        if isinstance(raw_findings, list)
        else []
    )
    methodology = (
        str(raw_result.get("methodology") or "").strip()
        or "Not identified in retrieved passages."
    )
    limitations = (
        str(raw_result.get("limitations") or "").strip()
        or "Not identified in retrieved passages."
    )

    validated = _validate_cited_passages(raw_result.get("cited_ids"), key_map)
    citations = [
        SummaryCitation(
            chunk_id=p.chunk_id,
            document_id=p.document_id,
            document_title=p.document_title,
            page_index=p.page_index,
            page_number=p.page_number,
            citation_label=f"[{idx}]",
            quoted_excerpt=_excerpt_for(p.content),
        )
        for idx, p in enumerate(validated, start=1)
    ]

    used_model = model_name or getattr(provider, "default_model", None) or "unknown"
    return PaperSummaryResponse(
        document_id=doc.id,
        document_title=doc.title or doc.original_filename,
        overview=overview,
        key_findings=key_findings,
        methodology=methodology,
        limitations=limitations,
        citations=citations,
        provider=provider.provider_name,
        model=used_model,
        generated_at=utc_now(),
    )
