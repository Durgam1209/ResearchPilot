from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class UserPreferences(BaseModel):
    default_provider: Literal["ollama", "hosted"] = "ollama"
    default_model: str | None = None
    default_search_mode: Literal["lexical", "hybrid"] = "hybrid"
    execute_agents_async: bool = True
    require_agent_approval: bool = False


class UserPreferencesUpdate(BaseModel):
    default_provider: Literal["ollama", "hosted"] | None = None
    default_model: str | None = Field(default=None, max_length=128)
    default_search_mode: Literal["lexical", "hybrid"] | None = None
    execute_agents_async: bool | None = None
    require_agent_approval: bool | None = None


class AuthRegisterRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=256)


class AuthLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class AuthUserSummary(BaseModel):
    id: str
    display_name: str
    email: str | None = None
    preferences: UserPreferences


class AuthSessionResponse(BaseModel):
    token: str
    expires_at: datetime
    user: AuthUserSummary


class AuthStatusResponse(BaseModel):
    auth_required: bool
    authenticated: bool
    user: AuthUserSummary | None = None
