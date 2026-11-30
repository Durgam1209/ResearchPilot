from typing import Any

from app.services.agents.contracts import (
    AgentEvidenceItem,
    PaperAnalystOutput,
    ResearchGapOutput,
)
from app.services.agents.tools import format_evidence_prompt, resolve_cited_evidence
from app.services.ai.base import AIProvider
from app.services.release2 import DISCOVER_SYSTEM_PROMPT


class ResearchGapAgent:
    """Identifies cross-paper contradictions, research gaps, questions, and hypotheses with uncertainty."""

    agent_name = "research_gap"

    def run(
        self,
        *,
        analyses: list[PaperAnalystOutput],
        passages: list[AgentEvidenceItem],
        provider: AIProvider,
        model: str | None = None,
    ) -> ResearchGapOutput:
        # Merge analyst evidence and discovery passages while capping prompt tokens cleanly
        merged: list[AgentEvidenceItem] = []
        seen_chunks: set[str] = set()
        for a in analyses:
            for ev in a.evidence:
                if ev.chunk_id not in seen_chunks:
                    seen_chunks.add(ev.chunk_id)
                    merged.append(ev)
        for ev in passages:
            if ev.chunk_id not in seen_chunks:
                seen_chunks.add(ev.chunk_id)
                merged.append(ev)

        prompt_passages = merged[:6]
        analyst_context = "\n".join(
            f"- {a.document_title}: limitations={a.limitations or 'not stated'}"
            for a in analyses
        )
        prompt, key_map = format_evidence_prompt(
            f"Analyze {len(analyses)} papers for contradictions, gaps, questions, and hypotheses.\n"
            f"Paper Analyst limitation notes:\n{analyst_context}",
            prompt_passages,
            max_chars=300,
        )
        raw = provider.generate_structured(
            prompt,
            system_prompt=DISCOVER_SYSTEM_PROMPT,
            model=model,
        )

        def _extract_group(json_key: str, *, require_multi_paper: bool = False) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            items = raw.get(json_key)
            if not isinstance(items, list):
                return out
            for entry in items[:3]:
                if not isinstance(entry, dict):
                    continue
                title = str(entry.get("title") or "").strip()
                desc = str(entry.get("description") or "").strip()
                rat = str(entry.get("rationale") or "").strip() or None
                if not title or not desc:
                    continue
                cits = resolve_cited_evidence(entry.get("cited_ids") or entry.get("citations"), key_map)
                if not cits:
                    continue
                distinct_docs = list(dict.fromkeys(c.document_id for c in cits))
                if require_multi_paper and len(distinct_docs) < 2:
                    continue
                out.append(
                    {
                        "title": title[:300],
                        "description": desc,
                        "rationale": rat,
                        "document_ids": distinct_docs,
                        "citations": [c.model_dump() for c in cits],
                    }
                )
            return out

        contradictions = _extract_group("contradictions", require_multi_paper=True)
        gaps = _extract_group("gaps")
        questions = _extract_group("research_questions")
        hypotheses = _extract_group("hypotheses")

        used_evidence: list[AgentEvidenceItem] = []
        used_chunks: set[str] = set()
        for grp in (contradictions, gaps, questions, hypotheses):
            for item in grp:
                for cit in item["citations"]:
                    if cit["chunk_id"] not in used_chunks:
                        used_chunks.add(cit["chunk_id"])
                        used_evidence.append(AgentEvidenceItem.model_validate(cit))

        uncertainty_notes = [
            "All discovered gaps, questions, and hypotheses are provisional candidates requiring domain expert validation.",
        ]
        if len({p.document_id for p in prompt_passages}) < 2:
            uncertainty_notes.append(
                "Fewer than two distinct papers contributed evidence passages; cross-paper contradiction coverage is limited."
            )

        return ResearchGapOutput(
            contradictions=contradictions,
            gaps=gaps,
            research_questions=questions,
            hypotheses=hypotheses,
            uncertainty_notes=uncertainty_notes,
            evidence=used_evidence,
        )
