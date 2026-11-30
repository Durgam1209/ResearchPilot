from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ScopeMode = Literal["all_papers", "selected_papers", "single_paper"]


class ProviderHealthResponse(BaseModel):
    provider: str
    status: str
    detail: str
    default_model: str | None = None
    available_models: list[str] = []


class ProvidersStatusResponse(BaseModel):
    active_provider: str
    providers: list[ProviderHealthResponse]


class ConversationScope(BaseModel):
    mode: ScopeMode = "all_papers"
    document_ids: list[str] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    mode: ScopeMode = "all_papers"
    document_ids: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class CitationResponse(BaseModel):
    id: str
    chunk_id: str
    document_id: str
    document_title: str
    page_index: int
    page_number: int
    citation_label: str | None
    quoted_excerpt: str


class MessageStructuredData(BaseModel):
    status: Literal["grounded", "insufficient_evidence"] = "grounded"
    direct_evidence: list[str] = Field(default_factory=list)
    interpretation: str | None = None
    limitations: str | None = None


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    structured: MessageStructuredData | None = None
    provider: str | None = None
    model: str | None = None
    citations: list[CitationResponse] = Field(default_factory=list)
    created_at: datetime


class ConversationSummaryResponse(BaseModel):
    id: str
    project_id: str
    title: str
    scope: ConversationScope
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationSummaryResponse]
    total: int


class ConversationDetailResponse(BaseModel):
    id: str
    project_id: str
    title: str
    scope: ConversationScope
    messages: list[MessageResponse]
    created_at: datetime
    updated_at: datetime


class AskQuestionRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=128)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Question cannot be blank")
        return stripped


class AskQuestionResponse(BaseModel):
    conversation_id: str
    user_message: MessageResponse
    assistant_message: MessageResponse


class PaperSummaryRequest(BaseModel):
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=128)


class SummaryCitation(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    page_index: int
    page_number: int
    citation_label: str
    quoted_excerpt: str


class PaperSummaryResponse(BaseModel):
    document_id: str
    document_title: str
    overview: str
    key_findings: list[str]
    methodology: str
    limitations: str
    citations: list[SummaryCitation]
    provider: str
    model: str
    generated_at: datetime
