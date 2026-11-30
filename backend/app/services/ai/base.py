from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class AIProviderError(RuntimeError):
    """Raised when a configured AI provider is unreachable, misconfigured, or returns invalid output."""

    def __init__(self, code: str, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    status: str  # "available" | "unavailable" | "not_configured"
    detail: str
    default_model: str | None = None
    available_models: list[str] | None = None


class AIProvider(ABC):
    """Provider-independent interface for local and hosted language models."""

    provider_name: str

    @abstractmethod
    def health_check(self) -> ProviderHealth:
        raise NotImplementedError

    @abstractmethod
    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        raise NotImplementedError

    @abstractmethod
    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        raise AIProviderError(
            "embedding_not_supported",
            f"Provider '{self.provider_name}' does not implement embeddings in Release 1.",
            501,
        )
