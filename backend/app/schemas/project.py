from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProjectStatus = Literal["active", "archived"]


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _clean_questions(values: list[str] | None) -> list[str]:
    if not values:
        return []
    cleaned: list[str] = []
    for item in values:
        stripped = item.strip()
        if stripped:
            cleaned.append(stripped)
    return cleaned


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    research_objective: str | None = Field(default=None, max_length=4000)
    research_questions: list[str] = Field(default_factory=list, max_length=25)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name cannot be blank")
        return stripped

    @field_validator("description", "research_objective")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("research_questions")
    @classmethod
    def normalize_questions(cls, values: list[str]) -> list[str]:
        return _clean_questions(values)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    research_objective: str | None = Field(default=None, max_length=4000)
    research_questions: list[str] | None = Field(default=None, max_length=25)
    status: ProjectStatus | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name cannot be blank")
        return stripped

    @field_validator("description", "research_objective")
    @classmethod
    def normalize_text(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("research_questions")
    @classmethod
    def normalize_questions(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return _clean_questions(values)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    research_objective: str | None
    research_questions: list[str]
    status: ProjectStatus
    owner_id: str | None
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int
