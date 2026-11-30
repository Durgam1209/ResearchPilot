from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentEvidenceItem(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    original_filename: str = ""
    page_index: int
    page_number: int
    quoted_excerpt: str
    score: float = 0.0


class DiscoveredDocumentSummary(BaseModel):
    document_id: str
    document_title: str
    matched_passages: int
    top_score: float
    sample_pages: list[int] = Field(default_factory=list)


class DiscoveryOutput(BaseModel):
    query: str
    documents: list[DiscoveredDocumentSummary] = Field(default_factory=list)
    passages: list[AgentEvidenceItem] = Field(default_factory=list)
    rationale: str = ""


class PaperAnalystOutput(BaseModel):
    document_id: str
    document_title: str
    mode: Literal["qa", "structured_extraction"]
    answer: str | None = None
    direct_evidence: list[str] = Field(default_factory=list)
    method_roles: dict[str, list[str]] = Field(default_factory=dict)
    structured_fields: dict[str, Any] = Field(default_factory=dict)
    limitations: str | None = None
    evidence: list[AgentEvidenceItem] = Field(default_factory=list)
    reused_cached_analysis: bool = False


class ComparisonOutput(BaseModel):
    document_ids: list[str] = Field(default_factory=list)
    document_titles: list[str] = Field(default_factory=list)
    dimensions: list[dict[str, Any]] = Field(default_factory=list)
    similarities: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)
    contradictions: list[dict[str, Any]] = Field(default_factory=list)
    scientific_summary: str | None = None
    evidence: list[AgentEvidenceItem] = Field(default_factory=list)


class ResearchGapOutput(BaseModel):
    contradictions: list[dict[str, Any]] = Field(default_factory=list)
    gaps: list[dict[str, Any]] = Field(default_factory=list)
    research_questions: list[dict[str, Any]] = Field(default_factory=list)
    hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)
    evidence: list[AgentEvidenceItem] = Field(default_factory=list)


class ReviewerIssue(BaseModel):
    severity: Literal["error", "warning"]
    category: Literal[
        "unsupported_claim",
        "citation_mismatch",
        "attribution_mismatch",
        "contradiction_scope",
        "overstatement",
    ]
    message: str
    reference_id: str | None = None


class ReviewerOutput(BaseModel):
    validation_status: Literal["passed", "needs_review", "failed"]
    checked_claims: int = 0
    supported_claims: int = 0
    issues: list[ReviewerIssue] = Field(default_factory=list)
    summary: str = ""


class WritingDraftSection(BaseModel):
    section_type: str
    title: str
    content: str


class WritingOutput(BaseModel):
    title: str
    sections: list[WritingDraftSection] = Field(default_factory=list)
    cited_document_ids: list[str] = Field(default_factory=list)
    included_finding_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    evidence: list[AgentEvidenceItem] = Field(default_factory=list)


class DatasetProfileSummary(BaseModel):
    dataset_id: str
    name: str
    file_format: str
    row_count: int
    column_count: int
    missing_cells: int = 0
    numeric_columns: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class DatasetAdvisorOutput(BaseModel):
    datasets: list[DatasetProfileSummary] = Field(default_factory=list)
    readiness_status: Literal["ready", "needs_attention", "no_datasets"] = "no_datasets"
    recommendations: list[str] = Field(default_factory=list)
    summary: str = ""


class ExperimentAssessment(BaseModel):
    experiment_id: str
    name: str
    status: str
    run_count: int
    planned_not_executed: bool = False
    dataset_id: str | None = None
    issues: list[str] = Field(default_factory=list)


class ExperimentAdvisorOutput(BaseModel):
    experiments: list[ExperimentAssessment] = Field(default_factory=list)
    planned_only_count: int = 0
    executed_count: int = 0
    recommendations: list[str] = Field(default_factory=list)
    summary: str = ""


class MetricAnalysisSummary(BaseModel):
    metric_name: str
    experiment_count: int
    run_count: int
    mean: float | None = None
    std: float | None = None
    ci_95_low: float | None = None
    ci_95_high: float | None = None
    best_experiment_id: str | None = None
    best_experiment_name: str | None = None
    best_value: float | None = None


class AnalysisAdvisorOutput(BaseModel):
    primary_metric: str | None = None
    available_metrics: list[str] = Field(default_factory=list)
    metric_summaries: list[MetricAnalysisSummary] = Field(default_factory=list)
    statistical_tests: list[dict[str, Any]] = Field(default_factory=list)
    key_observations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    referenced_experiment_ids: list[str] = Field(default_factory=list)
    summary: str = ""
