from collections import OrderedDict
import re

from app.services.agents.contracts import (
    AgentEvidenceItem,
    DiscoveredDocumentSummary,
    DiscoveryOutput,
)
from app.services.agents.tools import ProjectAgentToolkit

_TITLE_TOK_RE = re.compile(r"[a-z0-9]{3,}")


class LiteratureDiscoveryAgent:
    """Searches project-scoped literature and surfaces candidate papers with balanced per-paper provenance."""

    agent_name = "literature_discovery"

    def run(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        query: str,
        document_ids: list[str] | None = None,
        max_docs: int = 5,
    ) -> DiscoveryOutput:
        ready_docs = toolkit.list_ready_documents(document_ids or None)
        if not ready_docs:
            return DiscoveryOutput(
                query=query,
                documents=[],
                passages=[],
                rationale="No extracted ready documents exist in the selected project scope.",
            )

        # Rank documents whose title/filename matches named papers in the query first
        q_tokens = set(_TITLE_TOK_RE.findall(query.lower()))
        explicit_named: list[str] = []
        scored_docs = []
        for idx, d in enumerate(ready_docs):
            title_blob = f"{d.title or ''} {d.original_filename or ''}".lower()
            title_tokens = set(_TITLE_TOK_RE.findall(title_blob))
            title_hits = len(q_tokens & title_tokens)
            if title_hits > 0:
                explicit_named.append(d.id)
            scored_docs.append((title_hits, -idx, d))
        scored_docs.sort(key=lambda item: (-item[0], item[1]))

        # When the researcher explicitly named >=2 papers in All-Papers scope, prioritize those papers
        if not document_ids and len(explicit_named) >= 2:
            target_docs = [item[2] for item in scored_docs if item[2].id in explicit_named][:max_docs]
        else:
            target_docs = [item[2] for item in scored_docs[:max_docs]]

        scoped_ids = [d.id for d in target_docs]
        passages = toolkit.search_library(query, document_ids=scoped_ids, limit=max_docs * 3)

        by_doc: OrderedDict[str, list[AgentEvidenceItem]] = OrderedDict()
        for item in passages:
            by_doc.setdefault(item.document_id, []).append(item)

        # Ensure EVERY selected document gets dedicated passages (preventing 1 paper crowding out another)
        for doc in target_docs:
            existing = by_doc.get(doc.id, [])
            if len(existing) < 2:
                per_doc = toolkit.get_document_passages(doc.id, query=query, limit=3)
                seen = {p.chunk_id for p in existing}
                for p in per_doc:
                    if p.chunk_id not in seen:
                        seen.add(p.chunk_id)
                        existing.append(p)
                        passages.append(p)
                if existing:
                    by_doc[doc.id] = existing

        summaries: list[DiscoveredDocumentSummary] = []
        title_map = {d.id: (d.title or d.original_filename) for d in target_docs}
        for doc_id, doc_passages in list(by_doc.items())[:max_docs]:
            pages = sorted({p.page_number for p in doc_passages})
            top_score = max((p.score for p in doc_passages), default=0.0)
            summaries.append(
                DiscoveredDocumentSummary(
                    document_id=doc_id,
                    document_title=title_map.get(doc_id, doc_passages[0].document_title),
                    matched_passages=len(doc_passages),
                    top_score=round(top_score, 4),
                    sample_pages=pages,
                )
            )

        selected_ids = {s.document_id for s in summaries}
        filtered_passages = [p for p in passages if p.document_id in selected_ids]

        return DiscoveryOutput(
            query=query,
            documents=summaries,
            passages=filtered_passages,
            rationale=(
                f"Selected {len(summaries)} extracted paper(s) and {len(filtered_passages)} "
                f"grounded passage(s) scoped strictly to project {toolkit.project_id}."
            ),
        )
