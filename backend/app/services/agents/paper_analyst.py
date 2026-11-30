from typing import Any

from app.core.errors import AppError
from app.services.agents.contracts import AgentEvidenceItem, PaperAnalystOutput
from app.services.agents.tools import format_evidence_prompt, resolve_cited_evidence
from app.services.ai.base import AIProvider, AIProviderError
from app.services.release2 import (
    ANALYSIS_FIELDS,
    ANALYSIS_SYSTEM_PROMPT,
    _is_unknown_value,
    is_metadata_noise_claim,
)

ANALYST_QA_SYSTEM_PROMPT = (
    "You are ResearchPilot's Paper Analyst Agent. "
    "Answer ONLY using the provided passages for the single target paper. "
    "Distinguish proposed methods from cited prior/baseline work (e.g. TTT rotation); never attribute another paper's or baseline's method to this paper. "
    "If unsupported, state 'Not established by the retrieved evidence.' "
    "Keep answer <=50 words and direct_evidence <=2 short quotes/points. "
    'JSON only: {"answer": string, "direct_evidence": [string], "limitations": string_or_null, "cited_ids": ["P1"]}.'
)


class PaperAnalystAgent:
    """Analyzes a single paper and returns strictly evidence-linked findings or Q&A."""

    agent_name = "paper_analyst"

    def run_structured_analysis(
        self,
        *,
        document_id: str,
        document_title: str,
        passages: list[AgentEvidenceItem],
        provider: AIProvider,
        model: str | None = None,
        cached_fields: dict[str, Any] | None = None,
    ) -> PaperAnalystOutput:
        if cached_fields is not None:
            evidence: list[AgentEvidenceItem] = []
            seen: set[str] = set()
            for field_val in cached_fields.values():
                if not isinstance(field_val, dict):
                    continue
                for cit in field_val.get("citations") or []:
                    if isinstance(cit, dict) and cit.get("chunk_id") not in seen:
                        seen.add(str(cit["chunk_id"]))
                        evidence.append(AgentEvidenceItem.model_validate(cit))
            lim_entry = cached_fields.get("limitations")
            lim_val = (
                str(lim_entry.get("value"))
                if isinstance(lim_entry, dict) and lim_entry.get("value")
                else None
            )
            return PaperAnalystOutput(
                document_id=document_id,
                document_title=document_title,
                mode="structured_extraction",
                structured_fields=cached_fields,
                limitations=lim_val,
                evidence=evidence,
                reused_cached_analysis=True,
            )

        if not passages:
            raise AppError(
                "insufficient_text",
                f"Document '{document_title}' has no extracted passages for analysis.",
                409,
            )

        prompt, key_map = format_evidence_prompt(
            f"Extract dimensions ONLY for '{document_title}' (doc={document_id[:8]}).",
            passages[:6],
            max_chars=360,
        )
        raw = provider.generate_structured(
            prompt,
            system_prompt=ANALYSIS_SYSTEM_PROMPT,
            model=model,
        )

        normalized_fields: dict[str, Any] = {}
        collected_evidence: list[AgentEvidenceItem] = []
        seen_chunks: set[str] = set()

        for key, _label in ANALYSIS_FIELDS:
            item = raw.get(key)
            val = item.get("value") if isinstance(item, dict) else None
            cited_raw = (item.get("cited_ids") or item.get("citations")) if isinstance(item, dict) else None
            citations = resolve_cited_evidence(
                cited_raw, key_map, required_doc_id=document_id
            )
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
                for c in citations:
                    if c.chunk_id not in seen_chunks:
                        seen_chunks.add(c.chunk_id)
                        collected_evidence.append(c)

        lim_val = normalized_fields.get("limitations", {}).get("value")
        return PaperAnalystOutput(
            document_id=document_id,
            document_title=document_title,
            mode="structured_extraction",
            structured_fields=normalized_fields,
            limitations=lim_val,
            evidence=collected_evidence,
            reused_cached_analysis=False,
        )

    def run_qa(
        self,
        *,
        document_id: str,
        document_title: str,
        question: str,
        passages: list[AgentEvidenceItem],
        provider: AIProvider,
        model: str | None = None,
    ) -> PaperAnalystOutput:
        if not passages:
            return PaperAnalystOutput(
                document_id=document_id,
                document_title=document_title,
                mode="qa",
                answer=f"Insufficient evidence retrieved from '{document_title}' for this question.",
                direct_evidence=[],
                limitations="No matching passages were found in this document.",
                evidence=[],
            )

        prompt, key_map = format_evidence_prompt(
            f"Target paper: '{document_title}' (doc={document_id[:8]}). Question: {question}",
            passages[:4],
            max_chars=420,
        )
        raw = provider.generate_structured(
            prompt,
            system_prompt=ANALYST_QA_SYSTEM_PROMPT,
            model=model,
        )
        raw_answer = str(raw.get("answer") or "").strip()
        raw_ev = raw.get("direct_evidence")
        direct = (
            [str(x).strip() for x in raw_ev if str(x).strip()]
            if isinstance(raw_ev, list)
            else []
        )
        if not raw_answer and not direct:
            raise AIProviderError(
                "ai_empty_response",
                f"Paper Analyst returned an empty answer for '{document_title}'.",
                502,
            )
        answer = raw_answer or "; ".join(direct)
        raw_roles = raw.get("method_roles")
        method_roles: dict[str, list[str]] = {}
        if isinstance(raw_roles, dict):
            for role_k in ("proposed", "related_or_baselines"):
                vals = raw_roles.get(role_k)
                if isinstance(vals, list):
                    method_roles[role_k] = [str(v).strip() for v in vals if str(v).strip()][:5]
        limitations = str(raw.get("limitations") or "").strip() or None
        citations = resolve_cited_evidence(
            raw.get("cited_ids") or raw.get("citations"),
            key_map,
            required_doc_id=document_id,
        )
        return PaperAnalystOutput(
            document_id=document_id,
            document_title=document_title,
            mode="qa",
            answer=answer,
            direct_evidence=direct,
            method_roles=method_roles,
            limitations=limitations,
            evidence=citations,
        )
