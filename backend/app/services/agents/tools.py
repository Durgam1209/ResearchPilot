import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models.document import Document
from app.models.research_intelligence import PaperAnalysis, ResearchCandidate
from app.models.research_studio import Dataset, Experiment, ResearchFinding
from app.schemas.release3 import (
    DatasetResponse,
    ExperimentResponse,
    ResultsSummaryResponse,
    StatisticalAnalysisRequest,
    StatisticalAnalysisResponse,
)
from app.services import datasets as datasets_service
from app.services import experiments as experiments_service
from app.services.agents.contracts import AgentEvidenceItem
from app.services.retrieval import (
    RetrievedPassage,
    retrieve_evidence,
    retrieve_structured_analysis_evidence,
    retrieve_summary_evidence,
    validate_project_document_scope,
)


def _compact_excerpt(text: str, limit: int = 280) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 3].rstrip() + "..."


def passage_to_evidence(passage: RetrievedPassage) -> AgentEvidenceItem:
    return AgentEvidenceItem(
        chunk_id=passage.chunk_id,
        document_id=passage.document_id,
        document_title=passage.document_title,
        original_filename=passage.original_filename,
        page_index=passage.page_index,
        page_number=passage.page_number,
        quoted_excerpt=_compact_excerpt(passage.content, limit=480),
        score=passage.score,
    )


def format_evidence_prompt(
    header: str,
    passages: list[AgentEvidenceItem],
    *,
    max_chars: int = 420,
) -> tuple[str, dict[str, AgentEvidenceItem]]:
    """Format evidence items with strict per-paper provenance handles (P1..Pk)."""
    key_map: dict[str, AgentEvidenceItem] = {}
    blocks: list[str] = []
    for idx, item in enumerate(passages, start=1):
        key = f"P{idx}"
        key_map[key] = item
        key_map[item.chunk_id] = item
        snippet = _compact_excerpt(item.quoted_excerpt, limit=max_chars)
        fname = item.original_filename or item.document_title
        blocks.append(
            f"[{key}] {item.document_title} | {fname} | doc={item.document_id[:8]} | p.{item.page_number}\n{snippet}"
        )
    return f"{header}\n\nEvidence passages:\n\n" + "\n\n---\n\n".join(blocks), key_map


def format_grouped_evidence_prompt(
    header: str,
    passages: list[AgentEvidenceItem],
    *,
    max_chars: int = 300,
) -> tuple[str, dict[str, AgentEvidenceItem]]:
    """Format cross-paper passages strictly separated into per-paper sections to prevent source blending."""
    key_map: dict[str, AgentEvidenceItem] = {}
    grouped: dict[str, list[tuple[str, AgentEvidenceItem]]] = {}
    doc_headers: dict[str, str] = {}
    for idx, item in enumerate(passages, start=1):
        key = f"P{idx}"
        key_map[key] = item
        key_map[item.chunk_id] = item
        grouped.setdefault(item.document_id, []).append((key, item))
        fname = item.original_filename or item.document_title
        doc_headers[item.document_id] = f"{item.document_title} (file={fname}, doc={item.document_id[:8]})"

    sections: list[str] = []
    for doc_id, items in grouped.items():
        lines = [f"=== SOURCE PAPER: {doc_headers[doc_id]} ==="]
        for key, item in items:
            snippet = _compact_excerpt(item.quoted_excerpt, limit=max_chars)
            lines.append(f"[{key}] Page {item.page_number} | chunk={item.chunk_id[:8]}:\n{snippet}")
        sections.append("\n\n".join(lines))

    return f"{header}\n\nSeparated paper evidence:\n\n" + "\n\n====================\n\n".join(sections), key_map


def resolve_cited_evidence(
    raw_ids: object,
    key_map: dict[str, AgentEvidenceItem],
    *,
    required_doc_id: str | None = None,
) -> list[AgentEvidenceItem]:
    if not isinstance(raw_ids, list):
        return []
    resolved: list[AgentEvidenceItem] = []
    seen_chunks: set[str] = set()
    for item in raw_ids:
        raw_str = str(item).strip().strip("[]") if item is not None else ""
        if not raw_str:
            continue
        ev = key_map.get(raw_str)
        if ev is None:
            m = re.match(r"^(?:P)?(\d+)\b", raw_str, re.IGNORECASE)
            if m:
                ev = key_map.get(f"P{m.group(1)}")
        if ev is None:
            continue
        if required_doc_id is not None and ev.document_id != required_doc_id:
            continue
        if ev.chunk_id in seen_chunks:
            continue
        seen_chunks.add(ev.chunk_id)
        resolved.append(ev)
    return resolved


class ProjectAgentToolkit:
    """Strictly project-scoped retrieval and persistence toolkit shared by all agents."""

    def __init__(self, db: Session, project_id: str, settings: Settings | None = None) -> None:
        self.db = db
        self.project_id = project_id
        self.settings = settings

    def list_ready_documents(self, document_ids: list[str] | None = None) -> list[Document]:
        docs = validate_project_document_scope(self.db, self.project_id, document_ids)
        return [d for d in docs if d.extraction_status == "ready"]

    def search_library(
        self,
        query: str,
        *,
        document_ids: list[str] | None = None,
        limit: int = 8,
    ) -> list[AgentEvidenceItem]:
        passages = retrieve_evidence(
            self.db,
            self.project_id,
            query,
            document_ids=document_ids,
            limit=limit,
            settings=self.settings,
        )
        return [passage_to_evidence(p) for p in passages]

    def get_document_passages(
        self,
        document_id: str,
        *,
        query: str | None = None,
        limit: int = 4,
        structured_analysis: bool = False,
    ) -> list[AgentEvidenceItem]:
        # Validate project ownership unconditionally before reading any passage
        validate_project_document_scope(self.db, self.project_id, [document_id])
        if structured_analysis:
            passages = retrieve_structured_analysis_evidence(
                self.db, self.project_id, document_id, limit=limit
            )
            return [passage_to_evidence(p) for p in passages]
        if query:
            hits = self.search_library(query, document_ids=[document_id], limit=limit)
            if hits:
                # Ensure Page 1 Title/Abstract passage is present so paper identity & core objective are visible
                has_intro = any(h.page_number == 1 for h in hits)
                if not has_intro:
                    intro = retrieve_summary_evidence(self.db, self.project_id, document_id, limit=1)
                    if intro:
                        intro_ev = passage_to_evidence(intro[0])
                        if all(h.chunk_id != intro_ev.chunk_id for h in hits):
                            hits = [intro_ev, *hits[: max(1, limit - 1)]]
                return hits
        passages = retrieve_summary_evidence(self.db, self.project_id, document_id, limit=limit)
        return [passage_to_evidence(p) for p in passages]

    def get_cached_paper_analysis(self, document_id: str) -> PaperAnalysis | None:
        validate_project_document_scope(self.db, self.project_id, [document_id])
        return self.db.scalar(
            select(PaperAnalysis).where(
                PaperAnalysis.project_id == self.project_id,
                PaperAnalysis.document_id == document_id,
            )
        )

    def get_approved_candidates(self) -> list[ResearchCandidate]:
        return list(
            self.db.scalars(
                select(ResearchCandidate)
                .where(
                    ResearchCandidate.project_id == self.project_id,
                    ResearchCandidate.status == "accepted",
                )
                .order_by(ResearchCandidate.updated_at.desc())
            )
        )

    def get_project_findings(self) -> list[ResearchFinding]:
        return list(
            self.db.scalars(
                select(ResearchFinding)
                .where(ResearchFinding.project_id == self.project_id)
                .order_by(ResearchFinding.created_at.desc())
            )
        )

    def filter_valid_project_document_ids(self, candidate_doc_ids: list[str]) -> set[str]:
        if not candidate_doc_ids:
            return set()
        rows = self.db.scalars(
            select(Document.id).where(
                Document.project_id == self.project_id,
                Document.id.in_(candidate_doc_ids),
            )
        )
        return set(rows)

    def summarize_document_titles(self, document_ids: list[str]) -> dict[str, str]:
        docs = validate_project_document_scope(self.db, self.project_id, document_ids or None)
        return {d.id: d.title or d.original_filename for d in docs}

    @staticmethod
    def serialize_analysis_fields(record: PaperAnalysis) -> dict[str, Any]:
        return dict(record.fields_json or {})

    def list_project_datasets(self, dataset_ids: list[str] | None = None) -> list[DatasetResponse]:
        """List project-scoped datasets and verify explicit IDs belong to this project."""
        all_items = datasets_service.list_datasets(self.db, self.project_id)
        if not dataset_ids:
            return all_items
        by_id = {d.id: d for d in all_items}
        selected: list[DatasetResponse] = []
        for did in dataset_ids:
            if did not in by_id:
                raise AppError(
                    "dataset_not_found",
                    f"Dataset '{did}' was not found in project '{self.project_id}'.",
                    404,
                )
            selected.append(by_id[did])
        return selected

    def list_project_experiments(
        self, experiment_ids: list[str] | None = None
    ) -> list[ExperimentResponse]:
        """List project-scoped experiments and verify explicit IDs belong to this project."""
        all_items = experiments_service.list_experiments(self.db, self.project_id)
        if not experiment_ids:
            return all_items
        by_id = {e.id: e for e in all_items}
        selected: list[ExperimentResponse] = []
        for eid in experiment_ids:
            if eid not in by_id:
                raise AppError(
                    "experiment_not_found",
                    f"Experiment '{eid}' was not found in project '{self.project_id}'.",
                    404,
                )
            selected.append(by_id[eid])
        return selected

    def get_project_results_summary(
        self, experiment_ids: list[str] | None = None
    ) -> ResultsSummaryResponse:
        return experiments_service.get_results_summary(
            self.db, self.project_id, experiment_ids=experiment_ids
        )

    def run_project_statistics(
        self, payload: StatisticalAnalysisRequest
    ) -> StatisticalAnalysisResponse:
        return experiments_service.run_statistical_analysis(self.db, self.project_id, payload)

    def filter_valid_project_experiment_ids(self, candidate_exp_ids: list[str]) -> set[str]:
        if not candidate_exp_ids:
            return set()
        rows = self.db.scalars(
            select(Experiment.id).where(
                Experiment.project_id == self.project_id,
                Experiment.id.in_(candidate_exp_ids),
            )
        )
        return set(rows)

    def filter_valid_project_dataset_ids(self, candidate_ds_ids: list[str]) -> set[str]:
        if not candidate_ds_ids:
            return set()
        rows = self.db.scalars(
            select(Dataset.id).where(
                Dataset.project_id == self.project_id,
                Dataset.id.in_(candidate_ds_ids),
            )
        )
        return set(rows)
