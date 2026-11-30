from dataclasses import dataclass
from typing import Any

from app.services.agents.contracts import PaperAnalystOutput
from app.services.agents.reviewer import ReviewerAgent
from app.services.agents.tools import ProjectAgentToolkit


@dataclass(frozen=True)
class GoldenExtractionCase:
    document_id: str
    expected_keywords_by_field: dict[str, list[str]]


@dataclass(frozen=True)
class GoldenCitationCase:
    answer: str
    claims: list[str]
    cited_chunk_ids: list[str]
    expected_valid: bool


def evaluate_extraction_quality(
    outputs: list[PaperAnalystOutput],
    cases: list[GoldenExtractionCase],
) -> dict[str, Any]:
    """Compute field population rate and golden keyword recall across structured paper extractions."""
    by_doc = {o.document_id: o for o in outputs}
    total_fields = 0
    matched_fields = 0
    populated_fields = 0

    for case in cases:
        out = by_doc.get(case.document_id)
        fields = out.structured_fields if out is not None else {}
        for field_name, keywords in case.expected_keywords_by_field.items():
            total_fields += 1
            raw_val = str(fields.get(field_name) or "").strip()
            if raw_val:
                populated_fields += 1
            low = raw_val.lower()
            if all(kw.lower() in low for kw in keywords):
                matched_fields += 1

    completeness = (populated_fields / total_fields) if total_fields else 1.0
    keyword_accuracy = (matched_fields / total_fields) if total_fields else 1.0
    return {
        "total_fields": total_fields,
        "populated_fields": populated_fields,
        "matched_fields": matched_fields,
        "completeness": round(completeness, 4),
        "keyword_accuracy": round(keyword_accuracy, 4),
    }


def evaluate_citation_grounding(
    toolkit: ProjectAgentToolkit,
    cases: list[GoldenCitationCase],
    *,
    allowed_chunk_ids: set[str],
    evidence_lookup: dict[str, Any],
) -> dict[str, Any]:
    """Measure ReviewerAgent precision/recall on valid vs invalid/unsupported citation fixtures."""
    reviewer = ReviewerAgent()
    correct_decisions = 0
    invalid_cases = 0
    caught_invalid = 0

    for case in cases:
        ev_items = [evidence_lookup[cid] for cid in case.cited_chunk_ids if cid in evidence_lookup]
        res = reviewer.review_qa(
            toolkit,
            answer=case.answer,
            claims=case.claims,
            evidence=ev_items,
            allowed_chunk_ids=allowed_chunk_ids,
        )
        is_valid = res.validation_status == "passed"
        if is_valid == case.expected_valid:
            correct_decisions += 1
        if not case.expected_valid:
            invalid_cases += 1
            if not is_valid:
                caught_invalid += 1

    total = len(cases)
    return {
        "total_cases": total,
        "correct_decisions": correct_decisions,
        "decision_accuracy": round((correct_decisions / total) if total else 1.0, 4),
        "invalid_cases": invalid_cases,
        "false_claim_recall": round((caught_invalid / invalid_cases) if invalid_cases else 1.0, 4),
    }
