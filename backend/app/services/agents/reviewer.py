import re
from typing import Any

from app.services.agents.contracts import (
    AgentEvidenceItem,
    AnalysisAdvisorOutput,
    ComparisonOutput,
    DatasetAdvisorOutput,
    ExperimentAdvisorOutput,
    PaperAnalystOutput,
    ResearchGapOutput,
    ReviewerIssue,
    ReviewerOutput,
    WritingOutput,
)
from app.services.agents.tools import ProjectAgentToolkit

_CITE_TOKEN_RE = re.compile(r"\[@cite:([A-Za-z0-9_-]+)(?:\|p\.(\d+))?\]")
_OVERSTATEMENT_RE = re.compile(
    r"\b(proves?\s+conclusively|undeniably|always\s+outperforms|universal\s+truth|100%\s+certain|never\s+fails)\b",
    re.IGNORECASE,
)


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_TECH_METHOD_TERMS = (
    "rotation",
    "entropy",
    "consistency",
    "learnable",
    "pseudo-label",
    "pseudo label",
    "affine",
    "batch norm",
    "normalization",
    "contrastive",
)
_GENERIC_TITLE_TOKENS = {
    "test", "time", "adaptation", "domain", "generalization", "fully", "improved",
    "paper", "study", "model", "learning", "deep", "neural", "network", "image",
    "classification", "arxiv", "cvpr", "iclr", "neurips", "pdf", "method", "using",
}


def _distinctive_doc_aliases(title: str, filename: str = "") -> set[str]:
    blob = f"{title} {filename}".lower()
    raw_tokens = re.findall(r"[a-z]{3,}", blob)
    return {t for t in raw_tokens if t not in _GENERIC_TITLE_TOKENS}


class ReviewerAgent:
    """Validates claim-to-evidence support, source attribution, citation integrity, contradiction scope, and overstatements."""

    agent_name = "reviewer"

    def _detect_attribution_mismatches(
        self,
        text_blocks: list[str],
        evidence_items: list[AgentEvidenceItem],
        *,
        expected_docs: list[tuple[str, str, str]] | None = None,
    ) -> list[ReviewerIssue]:
        """Flag claims attributing a technical method to Paper A when only Paper B's evidence mentions it, or omitting citations for a named paper."""
        if not text_blocks:
            return []

        excerpts_by_doc: dict[str, str] = {}
        aliases_by_doc: dict[str, set[str]] = {}
        title_by_doc: dict[str, str] = {}
        for doc_id, doc_title, fname in expected_docs or []:
            aliases_by_doc.setdefault(doc_id, set()).update(_distinctive_doc_aliases(doc_title, fname))
            title_by_doc[doc_id] = doc_title
        for ev in evidence_items:
            excerpts_by_doc[ev.document_id] = (
                excerpts_by_doc.get(ev.document_id, "") + " " + ev.quoted_excerpt.lower()
            )
            aliases_by_doc.setdefault(ev.document_id, set()).update(
                _distinctive_doc_aliases(ev.document_title, ev.original_filename)
            )
            title_by_doc[ev.document_id] = ev.document_title

        # Only map an alias if it uniquely identifies a single document in evidence
        unique_alias_to_doc: dict[str, str] = {}
        for doc_id, aliases in aliases_by_doc.items():
            other_aliases = set().union(*(v for k, v in aliases_by_doc.items() if k != doc_id)) if len(aliases_by_doc) > 1 else set()
            for alias in aliases - other_aliases:
                unique_alias_to_doc[alias] = doc_id

        if not unique_alias_to_doc:
            return []

        issues: list[ReviewerIssue] = []
        seen_msgs: set[str] = set()
        cited_doc_ids = set(excerpts_by_doc.keys())
        for block in text_blocks:
            for sent in _SENTENCE_SPLIT_RE.split(block or ""):
                low = sent.lower()
                if any(neg in low for neg in ("not ", "never ", "unlike ", "whereas ", "not established", "insufficient evidence")):
                    continue
                named_docs = {
                    doc_id
                    for alias, doc_id in unique_alias_to_doc.items()
                    if re.search(rf"\b{re.escape(alias)}\b", low)
                }
                if len(named_docs) != 1:
                    continue
                target_doc_id = next(iter(named_docs))
                if target_doc_id not in cited_doc_ids:
                    msg = (
                        f"Missing paper citation: claim names '{title_by_doc.get(target_doc_id, target_doc_id)}' "
                        "without citing any passage from that paper."
                    )
                    if msg not in seen_msgs:
                        seen_msgs.add(msg)
                        issues.append(
                            ReviewerIssue(
                                severity="error",
                                category="attribution_mismatch",
                                message=msg,
                                reference_id=target_doc_id,
                            )
                        )
                    continue
                target_text = excerpts_by_doc.get(target_doc_id, "")
                for term in _TECH_METHOD_TERMS:
                    if term in low and term not in target_text:
                        other_supporting = [
                            title_by_doc[did]
                            for did, txt in excerpts_by_doc.items()
                            if did != target_doc_id and term in txt
                        ]
                        if other_supporting:
                            msg = (
                                f"Source attribution mismatch: claim associates '{term}' with "
                                f"'{title_by_doc[target_doc_id]}', but retrieved evidence for that paper "
                                f"does not mention '{term}' (found only in {', '.join(other_supporting[:2])})."
                            )
                            if msg not in seen_msgs:
                                seen_msgs.add(msg)
                                issues.append(
                                    ReviewerIssue(
                                        severity="error",
                                        category="attribution_mismatch",
                                        message=msg,
                                        reference_id=target_doc_id,
                                    )
                                )
        return issues

    def _check_evidence_refs(
        self,
        toolkit: ProjectAgentToolkit,
        evidence_items: list[AgentEvidenceItem],
        *,
        allowed_chunk_ids: set[str] | None,
    ) -> list[ReviewerIssue]:
        issues: list[ReviewerIssue] = []
        if not evidence_items:
            return issues

        doc_ids = list({e.document_id for e in evidence_items})
        valid_docs = toolkit.filter_valid_project_document_ids(doc_ids)

        for ev in evidence_items:
            if ev.document_id not in valid_docs:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Evidence references document '{ev.document_id}' outside project scope.",
                        reference_id=ev.chunk_id,
                    )
                )
            elif allowed_chunk_ids is not None and ev.chunk_id not in allowed_chunk_ids:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Cited chunk '{ev.chunk_id}' was not present in retrieved evidence.",
                        reference_id=ev.chunk_id,
                    )
                )
            if ev.page_number < 1:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Invalid page number ({ev.page_number}) on evidence '{ev.chunk_id}'.",
                        reference_id=ev.chunk_id,
                    )
                )
        return issues

    def review_qa(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        answer: str,
        claims: list[str],
        evidence: list[AgentEvidenceItem],
        allowed_chunk_ids: set[str] | None = None,
        expected_docs: list[tuple[str, str, str]] | None = None,
    ) -> ReviewerOutput:
        issues = self._check_evidence_refs(toolkit, evidence, allowed_chunk_ids=allowed_chunk_ids)
        issues.extend(
            self._detect_attribution_mismatches(
                [answer, *claims], evidence, expected_docs=expected_docs
            )
        )

        low_ans = (answer or "").lower()
        explicit_refusal = (
            "not established by the retrieved evidence" in low_ans
            or "insufficient evidence" in low_ans
        )

        checked = max(1, len(claims))
        has_error = any(i.severity == "error" for i in issues)
        supported = checked if (evidence and not has_error) or explicit_refusal else 0

        if answer and not evidence and not explicit_refusal:
            issues.append(
                ReviewerIssue(
                    severity="warning",
                    category="unsupported_claim",
                    message="Answer lacks verified passage citations; treat claims as unverified.",
                )
            )
        if _OVERSTATEMENT_RE.search(answer):
            issues.append(
                ReviewerIssue(
                    severity="warning",
                    category="overstatement",
                    message="Language contains strong universal claim phrasing unsupported by bounded literature evidence.",
                )
            )

        status = self._derive_status(issues)
        return ReviewerOutput(
            validation_status=status,
            checked_claims=checked,
            supported_claims=supported,
            issues=issues,
            summary=f"Reviewer validated {supported}/{checked} claim group(s) with {len(evidence)} evidence ref(s).",
        )

    def review_comparison(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        analyses: list[PaperAnalystOutput],
        comparison: ComparisonOutput,
    ) -> ReviewerOutput:
        allowed_chunks = {ev.chunk_id for a in analyses for ev in a.evidence}
        issues = self._check_evidence_refs(
            toolkit, comparison.evidence, allowed_chunk_ids=allowed_chunks
        )

        checked = 0
        supported = 0
        for row in comparison.dimensions:
            for cell in row.get("cells", []):
                if cell.get("status") == "identified":
                    checked += 1
                    cits = cell.get("citations") or []
                    cell_doc_id = cell.get("document_id")
                    cross_doc = [
                        c for c in cits
                        if isinstance(c, dict) and c.get("document_id") != cell_doc_id
                    ]
                    if cross_doc:
                        issues.append(
                            ReviewerIssue(
                                severity="error",
                                category="attribution_mismatch",
                                message=f"Cell '{row.get('label')}' for '{cell.get('document_title')}' cites passages from a different paper.",
                                reference_id=str(cell_doc_id or ""),
                            )
                        )
                    elif cits:
                        supported += 1
                    else:
                        issues.append(
                            ReviewerIssue(
                                severity="error",
                                category="unsupported_claim",
                                message=f"Identified cell for {row.get('label')} has no citation references.",
                            )
                        )

        for contr in comparison.contradictions:
            checked += 1
            cits = contr.get("citations") or []
            distinct_docs = {c.get("document_id") for c in cits if isinstance(c, dict)}
            if len(distinct_docs) < 2:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="contradiction_scope",
                        message=f"Contradiction '{contr.get('title')}' must cite at least two distinct papers.",
                    )
                )
            else:
                supported += 1

        status = self._derive_status(issues)
        return ReviewerOutput(
            validation_status=status,
            checked_claims=checked,
            supported_claims=supported,
            issues=issues,
            summary=f"Reviewer verified {supported}/{checked} comparison cell(s)/contradiction(s).",
        )

    def review_gaps(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        gap_output: ResearchGapOutput,
        allowed_chunk_ids: set[str] | None = None,
    ) -> ReviewerOutput:
        issues = self._check_evidence_refs(
            toolkit, gap_output.evidence, allowed_chunk_ids=allowed_chunk_ids
        )
        checked = 0
        supported = 0

        for contr in gap_output.contradictions:
            checked += 1
            distinct_docs = set(contr.get("document_ids") or [])
            if len(distinct_docs) < 2:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="contradiction_scope",
                        message=f"Contradiction '{contr.get('title')}' cites fewer than two distinct papers.",
                    )
                )
            else:
                supported += 1

        for grp_name, grp in (
            ("gap", gap_output.gaps),
            ("research_question", gap_output.research_questions),
            ("hypothesis", gap_output.hypotheses),
        ):
            for item in grp:
                checked += 1
                if not item.get("citations"):
                    issues.append(
                        ReviewerIssue(
                            severity="error",
                            category="unsupported_claim",
                            message=f"Candidate {grp_name} '{item.get('title')}' lacks evidence citations.",
                        )
                    )
                else:
                    supported += 1
                desc = str(item.get("description") or "")
                if _OVERSTATEMENT_RE.search(desc):
                    issues.append(
                        ReviewerIssue(
                            severity="warning",
                            category="overstatement",
                            message=f"Candidate '{item.get('title')}' uses overly definitive language.",
                        )
                    )

        if checked == 0:
            issues.append(
                ReviewerIssue(
                    severity="warning",
                    category="unsupported_claim",
                    message="No grounded research gap or hypothesis candidates met citation requirements.",
                )
            )

        status = self._derive_status(issues)
        return ReviewerOutput(
            validation_status=status,
            checked_claims=checked,
            supported_claims=supported,
            issues=issues,
            summary=f"Reviewer checked {checked} candidate insight(s): {supported} grounded, {len(issues)} issue(s).",
        )

    def review_writing(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        writing: WritingOutput,
        allowed_chunk_ids: set[str] | None = None,
    ) -> ReviewerOutput:
        issues = self._check_evidence_refs(
            toolkit, writing.evidence, allowed_chunk_ids=allowed_chunk_ids
        )
        valid_docs = toolkit.filter_valid_project_document_ids(writing.cited_document_ids)
        token_docs: list[str] = []
        for sec in writing.sections:
            for match in _CITE_TOKEN_RE.finditer(sec.content or ""):
                token_docs.append(match.group(1))
            if _OVERSTATEMENT_RE.search(sec.content or ""):
                issues.append(
                    ReviewerIssue(
                        severity="warning",
                        category="overstatement",
                        message=f"Section '{sec.title}' contains strong overstatement phrasing.",
                    )
                )

        valid_token_docs = toolkit.filter_valid_project_document_ids(token_docs)
        checked = max(len(token_docs), len(writing.sections))
        bad_tokens = [d for d in token_docs if d not in valid_token_docs]
        for bad in bad_tokens:
            issues.append(
                ReviewerIssue(
                    severity="error",
                    category="citation_mismatch",
                    message=f"Manuscript draft cites missing/unauthorized document ID '{bad}'.",
                    reference_id=bad,
                )
            )
        for doc_id in writing.cited_document_ids:
            if doc_id not in valid_docs:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Listed reference '{doc_id}' is not in this project's library.",
                        reference_id=doc_id,
                    )
                )

        if writing.sections and not token_docs:
            issues.append(
                ReviewerIssue(
                    severity="warning",
                    category="unsupported_claim",
                    message="Draft contains no inline [@cite:<document_id>] library citation tokens.",
                )
            )

        supported = max(0, len(token_docs) - len(bad_tokens))
        status = self._derive_status(issues)
        return ReviewerOutput(
            validation_status=status,
            checked_claims=checked,
            supported_claims=supported,
            issues=issues,
            summary=f"Reviewer audited {len(writing.sections)} section(s) and {len(token_docs)} inline citation(s).",
        )

    def review_studio_advisory(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        dataset_out: DatasetAdvisorOutput,
        experiment_out: ExperimentAdvisorOutput,
        analysis_out: AnalysisAdvisorOutput,
    ) -> ReviewerOutput:
        """Audit Research Studio advisor provenance and guard against fabricated planned-run claims."""
        issues: list[ReviewerIssue] = []

        valid_ds = toolkit.filter_valid_project_dataset_ids(
            [d.dataset_id for d in dataset_out.datasets]
        )
        for d in dataset_out.datasets:
            if d.dataset_id not in valid_ds:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Dataset reference '{d.dataset_id}' is outside project scope.",
                        reference_id=d.dataset_id,
                    )
                )

        valid_exps = toolkit.filter_valid_project_experiment_ids(
            [e.experiment_id for e in experiment_out.experiments]
            + analysis_out.referenced_experiment_ids
        )
        planned_ids = {
            e.experiment_id for e in experiment_out.experiments if e.planned_not_executed
        }
        for exp_id in analysis_out.referenced_experiment_ids:
            if exp_id not in valid_exps:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="citation_mismatch",
                        message=f"Analysis references experiment '{exp_id}' outside project scope.",
                        reference_id=exp_id,
                    )
                )
            elif exp_id in planned_ids:
                issues.append(
                    ReviewerIssue(
                        severity="error",
                        category="unsupported_claim",
                        message=(
                            f"Analysis cited planned experiment '{exp_id}' (0 runs) as executed."
                        ),
                        reference_id=exp_id,
                    )
                )

        if _OVERSTATEMENT_RE.search(analysis_out.summary or ""):
            issues.append(
                ReviewerIssue(
                    severity="warning",
                    category="overstatement",
                    message="Analysis interpretation uses strong universal phrasing for limited sample sizes.",
                )
            )
        for obs in analysis_out.key_observations:
            if _OVERSTATEMENT_RE.search(obs):
                issues.append(
                    ReviewerIssue(
                        severity="warning",
                        category="overstatement",
                        message="Observation overstates statistical certainty.",
                    )
                )

        checked = max(
            1,
            len(dataset_out.datasets)
            + len(experiment_out.experiments)
            + len(analysis_out.metric_summaries),
        )
        error_count = sum(1 for i in issues if i.severity == "error")
        supported = max(0, checked - error_count)
        status = self._derive_status(issues)
        return ReviewerOutput(
            validation_status=status,
            checked_claims=checked,
            supported_claims=supported,
            issues=issues,
            summary=(
                f"Reviewer verified {len(dataset_out.datasets)} dataset(s), "
                f"{len(experiment_out.experiments)} experiment(s), and "
                f"{len(analysis_out.metric_summaries)} metric summary(ies)."
            ),
        )

    @staticmethod
    def _derive_status(issues: list[ReviewerIssue]) -> str:
        if any(i.severity == "error" for i in issues):
            return "failed"
        if issues:
            return "needs_review"
        return "passed"
