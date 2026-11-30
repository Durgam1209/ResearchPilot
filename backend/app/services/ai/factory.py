from app.core.config import Settings
from app.core.errors import AppError
from app.services.ai.base import AIProvider, ProviderHealth
from app.services.ai.hosted import HostedAPIProvider
from app.services.ai.ollama import OllamaProvider


def get_ai_provider(settings: Settings, provider_name: str | None = None) -> AIProvider:
    chosen = (provider_name or settings.ai_provider).strip().lower()
    if chosen == "ollama":
        return OllamaProvider(settings)
    if chosen == "hosted":
        return HostedAPIProvider(settings)
    raise AppError("invalid_ai_provider", f"Unknown AI provider '{chosen}'.", 400)


def list_provider_statuses(settings: Settings) -> list[ProviderHealth]:
    return [
        OllamaProvider(settings).health_check(),
        HostedAPIProvider(settings).health_check(),
    ]
