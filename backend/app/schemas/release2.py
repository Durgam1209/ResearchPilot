from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

AnalysisFieldKey = Literal[
    "objective",
    "methodology",
    "adaptation_objective",
    "parameters_updated",
    "model",
    "procedure",
    "dataset",
    "metrics",
    "results",
    "reported_benefits",
    "limitations",
    "failure_cases_and_assumptions",
    "future_work",
]

CandidateKind = Literal["gap", "contradiction", "research_question", "hypothesis"]
CandidateStatus = Literal["candidate", "accepted", "rejected"]


class EvidenceReference(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    original_filename: str = ""
    page_index: int
    page_number: int
    quoted_excerpt: str


class StructuredFieldValue(BaseModel):
    field: AnalysisFieldKey
    label: str
    value: str | None = None
    status: Literal["identified", "not_identified"] = "not_identified"
    citations: list[EvidenceReference] = Field(default_factory=list)


class PaperAnalysisRequest(BaseModel):
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=128)
    refresh: bool = False


class PaperAnalysisResponse(BaseModel):
    id: str
    project_id: str
    document_id: str
    document_title: str
    is_provisional: bool = True
    provider: str
    model: str
    prompt_version: str
    fields: list[StructuredFieldValue]
    created_at: datetime
    updated_at: datetime


class ComparisonRequest(BaseModel):
    document_ids: list[str] = Field(..., min_length=2, max_length=10)
    title: str | None = Field(default=None, max_length=255)
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=128)
    refresh: bool = False


class ComparisonCell(BaseModel):
    document_id: str
    document_title: str
    value: str | None = None
    status: Literal["identified", "not_identified"] = "not_identified"
    citations: list[EvidenceReference] = Field(default_factory=list)


class ComparisonDimensionRow(BaseModel):
    dimension: AnalysisFieldKey
    label: str
    cells: list[ComparisonCell]


class PaperComparisonResponse(BaseModel):
    id: str
    project_id: str
    title: str
    document_ids: list[str]
    document_titles: list[str]
    dimensions: list[ComparisonDimensionRow]
    is_provisional: bool = True
    created_at: datetime


class PaperComparisonListResponse(BaseModel):
    items: list[PaperComparisonResponse]
    total: int


class DiscoverInsightsRequest(BaseModel):
    document_ids: list[str] = Field(default_factory=list, max_length=12)
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=128)


class ResearchCandidateResponse(BaseModel):
    id: str
    project_id: str
    kind: CandidateKind
    title: str
    description: str
    rationale: str | None = None
    document_ids: list[str]
    citations: list[EvidenceReference] = Field(default_factory=list)
    status: CandidateStatus
    reviewer_note: str | None = None
    is_provisional: bool = True
    provider: str
    model: str
    created_at: datetime
    updated_at: datetime


class ResearchCandidateListResponse(BaseModel):
    items: list[ResearchCandidateResponse]
    total: int


class ResearchCandidateUpdate(BaseModel):
    status: CandidateStatus | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    reviewer_note: str | None = Field(default=None, max_length=2000)

    @field_validator("title", "description", "reviewer_note")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None
