from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HighlightColor = Literal["amber", "blue", "green", "pink"]


class NoteCreate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    content: str = Field(..., min_length=1, max_length=20000)
    page_index: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Note content cannot be blank")
        return stripped


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    page_index: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Note content cannot be blank")
        return stripped


class NoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    document_id: str | None
    page_index: int | None
    title: str | None
    content: str
    created_at: datetime
    updated_at: datetime


class NoteListResponse(BaseModel):
    items: list[NoteResponse]
    total: int


class HighlightCreate(BaseModel):
    page_index: int = Field(..., ge=0)
    selected_text: str = Field(..., min_length=1, max_length=10000)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=0)
    color: HighlightColor = "amber"
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("selected_text")
    @classmethod
    def validate_selected_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Highlighted passage cannot be blank")
        return stripped

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def validate_offsets(self) -> "HighlightCreate":
        if self.start_offset is not None and self.end_offset is not None:
            if self.end_offset <= self.start_offset:
                raise ValueError("end_offset must be greater than start_offset")
        return self


class HighlightUpdate(BaseModel):
    color: HighlightColor | None = None
    note: str | None = Field(default=None, max_length=4000)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class HighlightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    page_index: int
    selected_text: str
    start_offset: int | None
    end_offset: int | None
    color: HighlightColor
    note: str | None
    created_at: datetime


class HighlightListResponse(BaseModel):
    items: list[HighlightResponse]
    total: int


class DocumentSearchMatch(BaseModel):
    page_id: str
    page_index: int
    page_number: int
    match_count: int
    snippet: str
    first_offset: int


class DocumentSearchResponse(BaseModel):
    document_id: str
    query: str
    total_matches: int
    matches: list[DocumentSearchMatch]
