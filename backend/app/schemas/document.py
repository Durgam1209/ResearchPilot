from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ExtractionStatus = Literal["uploaded", "queued", "extracting", "indexing", "ready", "failed"]
ReadingStatus = Literal["unread", "reading", "read"]
PageExtractionStatus = Literal["success", "empty", "failed"]


class ProcessingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    document_id: str | None
    job_type: str
    status: Literal["queued", "running", "completed", "failed"]
    attempts: int
    max_attempts: int
    progress: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime


class AttentionJobResponse(BaseModel):
    id: str
    project_id: str
    project_name: str
    document_id: str | None
    document_title: str | None
    job_type: str
    status: Literal["queued", "running", "completed", "failed"]
    attempts: int
    max_attempts: int
    error_message: str | None
    updated_at: datetime


class AttentionJobListResponse(BaseModel):
    items: list[AttentionJobResponse]
    total: int


class DocumentResponse(BaseModel):
    id: str
    project_id: str
    original_filename: str
    mime_type: str
    file_size: int
    sha256: str
    title: str | None
    authors: list[str]
    publication_year: int | None
    page_count: int | None
    extraction_status: ExtractionStatus
    extraction_error: str | None
    extraction_warnings: list[str]
    reading_status: ReadingStatus
    tags: list[str]
    last_opened_at: datetime | None
    created_at: datetime
    updated_at: datetime
    latest_job: ProcessingJobResponse | None = None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    authors: list[str] | None = Field(default=None, max_length=50)
    publication_year: int | None = Field(default=None, ge=1400, le=2100)
    reading_status: ReadingStatus | None = None
    tags: list[str] | None = Field(default=None, max_length=30)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("authors", "tags")
    @classmethod
    def normalize_string_list(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        seen: set[str] = set()
        cleaned: list[str] = []
        for item in values:
            stripped = item.strip()
            if stripped and stripped not in seen:
                seen.add(stripped)
                cleaned.append(stripped)
        return cleaned


class DocumentPageResponse(BaseModel):
    id: str
    document_id: str
    page_index: int
    page_number: int
    extracted_text: str
    extraction_status: PageExtractionStatus
    extraction_metadata: dict[str, Any] | None = None


class DocumentPagesResponse(BaseModel):
    document_id: str
    page_count: int
    pages: list[DocumentPageResponse]
