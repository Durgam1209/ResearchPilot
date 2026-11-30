from typing import Any

from app.services.agents.contracts import (
    AgentEvidenceItem,
    ComparisonOutput,
    PaperAnalystOutput,
)
from app.services.agents.tools import (
    format_grouped_evidence_prompt,
    resolve_cited_evidence,
)
from app.services.ai.base import AIProvider
from app.services.release2 import COMPARISON_DIMENSIONS

COMPARISON_AGENT_SYSTEM_PROMPT = (
    "You are ResearchPilot's Comparison Agent. "
    "Compare the structured findings across the separated source papers ONLY using the evidence passages. "
    "Rules: (1) Keep each method, objective, dataset, metric, result, and limitation strictly attributed to its original paper. "
    "(2) Distinguish proposed methods from cited related/baseline methods (never blend them). "
    "(3) Contradictions MUST cite at least two distinct papers. "
    "(4) Never fabricate numbers or fill missing facts from external knowledge. "
    'Respond strictly as JSON: {"scientific_summary": string, "similarities": [string], "differences": [string], '
    '"contradictions": [{"title": string, "description": string, "cited_ids": ["P1", "P2"]}]}.'
)


class ComparisonAgent:
    """Compares structured paper findings from Paper Analysts to surface alignments and conflicts."""

    agent_name = "comparison"

    def run(
        self,
        *,
        analyses: list[PaperAnalystOutput],
        provider: AIProvider | None = None,
        model: str | None = None,
        run_llm_synthesis: bool = True,
    ) -> ComparisonOutput:
        doc_ids = [a.document_id for a in analyses]
        doc_titles = [a.document_title for a in analyses]
        by_id = {a.document_id: a for a in analyses}

        matrix_rows: list[dict[str, Any]] = []
        all_evidence: list[AgentEvidenceItem] = []
        seen_chunks: set[str] = set()

        for dim_key, dim_label in COMPARISON_DIMENSIONS:
            cells: list[dict[str, Any]] = []
            for doc_id in doc_ids:
                analyst_out = by_id[doc_id]
                field_entry = analyst_out.structured_fields.get(dim_key)
                if isinstance(field_entry, dict) and field_entry.get("status") == "identified" and field_entry.get("value"):
                    cits = field_entry.get("citations") or []
                    cells.append(
                        {
                            "document_id": doc_id,
                            "document_title": analyst_out.document_title,
                            "value": field_entry.get("value"),
                            "status": "identified",
                            "citations": cits,
                        }
                    )
                    for cit in cits:
                        if isinstance(cit, dict) and cit.get("chunk_id") not in seen_chunks:
                            seen_chunks.add(str(cit["chunk_id"]))
                            all_evidence.append(AgentEvidenceItem.model_validate(cit))
                else:
                    cells.append(
                        {
                            "document_id": doc_id,
                            "document_title": analyst_out.document_title,
                            "value": None,
                            "status": "not_identified",
                            "citations": [],
                        }
                    )
            matrix_rows.append({"dimension": dim_key, "label": dim_label, "cells": cells})

        similarities: list[str] = []
        differences: list[str] = []
        contradictions: list[dict[str, Any]] = []
        scientific_summary: str | None = None

        # Deterministic coverage summary across dimensions
        identified_dims = 0
        for row in matrix_rows:
            identified_cells = [c for c in row["cells"] if c["status"] == "identified"]
            if identified_cells:
                identified_dims += 1
            if len(identified_cells) >= 2:
                vals = {str(c["value"]).strip().lower() for c in identified_cells}
                if len(vals) == 1:
                    similarities.append(f"{row['label']}: papers report matching details.")
                else:
                    differences.append(
                        f"{row['label']}: differs across papers ("
                        + "; ".join(f"{c['document_title']}: {str(c['value'])[:85]}" for c in identified_cells[:3])
                        + ")."
                    )

        if run_llm_synthesis and provider is not None and len(all_evidence) >= 2:
            summary_lines = [
                f"- {a.document_title}: "
                + ", ".join(
                    f"{k}={a.structured_fields[k]['value']}"
                    for k, _ in COMPARISON_DIMENSIONS
                    if isinstance(a.structured_fields.get(k), dict)
                    and a.structured_fields[k].get("status") == "identified"
                )
                for a in analyses
            ]
            prompt, key_map = format_grouped_evidence_prompt(
                "Compare separated per-paper analyst findings cleanly:\n" + "\n".join(summary_lines),
                all_evidence[:8],
                max_chars=260,
            )
            raw = provider.generate_structured(
                prompt,
                system_prompt=COMPARISON_AGENT_SYSTEM_PROMPT,
                model=model,
            )
            if isinstance(raw.get("scientific_summary"), str) and raw["scientific_summary"].strip():
                scientific_summary = raw["scientific_summary"].strip()
            if isinstance(raw.get("similarities"), list) and raw["similarities"]:
                similarities = [str(s).strip() for s in raw["similarities"] if str(s).strip()][:5]
            if isinstance(raw.get("differences"), list) and raw["differences"]:
                differences = [str(d).strip() for d in raw["differences"] if str(d).strip()][:5]
            if isinstance(raw.get("contradictions"), list):
                for item in raw["contradictions"][:3]:
                    if not isinstance(item, dict):
                        continue
                    cits = resolve_cited_evidence(item.get("cited_ids") or item.get("citations"), key_map)
                    distinct_docs = {c.document_id for c in cits}
                    if len(distinct_docs) >= 2 and item.get("title") and item.get("description"):
                        contradictions.append(
                            {
                                "title": str(item["title"]).strip(),
                                "description": str(item["description"]).strip(),
                                "citations": [c.model_dump() for c in cits],
                            }
                        )

        if not scientific_summary:
            scientific_summary = (
                f"Compared {', '.join(doc_titles)} across {identified_dims}/{len(COMPARISON_DIMENSIONS)} "
                f"evidence-backed dimension(s); {len(differences)} explicit difference(s) and {len(contradictions)} conflict(s) surfaced."
            )

        return ComparisonOutput(
            document_ids=doc_ids,
            document_titles=doc_titles,
            dimensions=matrix_rows,
            similarities=similarities,
            differences=differences,
            contradictions=contradictions,
            scientific_summary=scientific_summary,
            evidence=all_evidence,
        )
