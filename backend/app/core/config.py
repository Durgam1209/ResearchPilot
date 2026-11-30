from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_name: str = Field(default="ResearchPilot", validation_alias="RESEARCHPILOT_APP_NAME")
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = Field(
        default="development",
        validation_alias="RESEARCHPILOT_ENVIRONMENT",
    )
    data_dir: Path = Field(
        default_factory=lambda: Path.home() / "ResearchPilotData",
        validation_alias="RESEARCHPILOT_DATA_DIR",
    )
    database_url: str | None = Field(default=None, validation_alias="DATABASE_URL")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="RESEARCHPILOT_CORS_ORIGINS",
    )
    worker_poll_seconds: float = Field(
        default=5.0,
        ge=0.2,
        le=3600.0,
        validation_alias="RESEARCHPILOT_WORKER_POLL_SECONDS",
    )
    worker_lease_seconds: int = Field(
        default=300,
        ge=10,
        le=86400,
        validation_alias="RESEARCHPILOT_WORKER_LEASE_SECONDS",
    )
    max_upload_bytes: int = Field(
        default=50 * 1024 * 1024,
        ge=1024,
        le=500 * 1024 * 1024,
        validation_alias="RESEARCHPILOT_MAX_UPLOAD_BYTES",
    )
    ai_provider: Literal["ollama", "hosted"] = Field(
        default="ollama",
        validation_alias="RESEARCHPILOT_AI_PROVIDER",
    )
    ollama_url: str = Field(
        default="http://127.0.0.1:11434",
        validation_alias="RESEARCHPILOT_OLLAMA_URL",
    )
    ollama_model: str = Field(
        default="llama3.2",
        validation_alias="RESEARCHPILOT_OLLAMA_MODEL",
    )
    ollama_embed_model: str = Field(
        default="nomic-embed-text",
        validation_alias="RESEARCHPILOT_OLLAMA_EMBED_MODEL",
    )
    ollama_num_ctx: int = Field(
        default=1536,
        ge=512,
        le=32768,
        validation_alias="RESEARCHPILOT_OLLAMA_NUM_CTX",
    )
    ollama_num_predict: int = Field(
        default=350,
        ge=64,
        le=4096,
        validation_alias="RESEARCHPILOT_OLLAMA_NUM_PREDICT",
    )
    ollama_keep_alive: str = Field(
        default="3m",
        validation_alias="RESEARCHPILOT_OLLAMA_KEEP_ALIVE",
    )
    ollama_num_thread: int | None = Field(
        default=None,
        ge=1,
        le=64,
        validation_alias="RESEARCHPILOT_OLLAMA_NUM_THREAD",
    )
    auto_embed_on_extract: bool = Field(
        default=False,
        validation_alias="RESEARCHPILOT_AUTO_EMBED_ON_EXTRACT",
    )
    ai_timeout_seconds: float = Field(
        default=300.0,
        ge=5.0,
        le=600.0,
        validation_alias="RESEARCHPILOT_AI_TIMEOUT_SECONDS",
    )
    hosted_api_base_url: str = Field(
        default="",
        validation_alias="RESEARCHPILOT_HOSTED_API_BASE_URL",
    )
    hosted_api_key: str = Field(
        default="",
        validation_alias="RESEARCHPILOT_HOSTED_API_KEY",
    )
    hosted_model: str = Field(
        default="",
        validation_alias="RESEARCHPILOT_HOSTED_MODEL",
    )
    ocr_enabled: bool = Field(
        default=True,
        validation_alias="RESEARCHPILOT_OCR_ENABLED",
    )
    ocr_auto_enqueue: bool = Field(
        default=True,
        validation_alias="RESEARCHPILOT_OCR_AUTO_ENQUEUE",
    )
    ocr_dpi: int = Field(
        default=200,
        ge=72,
        le=400,
        validation_alias="RESEARCHPILOT_OCR_DPI",
    )
    auth_required: bool = Field(
        default=False,
        validation_alias="RESEARCHPILOT_AUTH_REQUIRED",
    )
    session_secret: str = Field(
        default="researchpilot-local-dev-secret-change-for-lan",
        validation_alias="RESEARCHPILOT_SESSION_SECRET",
    )
    session_ttl_hours: int = Field(
        default=168,
        ge=1,
        le=720,
        validation_alias="RESEARCHPILOT_SESSION_TTL_HOURS",
    )

    @property
    def resolved_data_dir(self) -> Path:
        return self.data_dir.expanduser().resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url and self.database_url.strip():
            return self.database_url.strip()
        db_path = self.resolved_data_dir / "database" / "researchpilot.db"
        return f"sqlite:///{db_path}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def ensure_data_directories(self) -> None:
        root = self.resolved_data_dir
        for subdir in ("database", "documents", "exports", "cache", "logs", "backups"):
            (root / subdir).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
