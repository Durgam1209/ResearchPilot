import json
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.services.ai.base import AIProvider, AIProviderError, ProviderHealth
from app.services.ai.ollama import extract_json_object
from app.services.ai.telemetry import record_inference


class HostedAPIProvider(AIProvider):
    """OpenAI-compatible hosted API adapter configured strictly via server environment variables."""

    provider_name = "hosted"

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.hosted_api_base_url.rstrip("/")
        self.api_key = settings.hosted_api_key.strip()
        self.default_model = settings.hosted_model.strip()
        self.timeout = settings.ai_timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.default_model)

    def health_check(self) -> ProviderHealth:
        if not self.is_configured:
            return ProviderHealth(
                provider=self.provider_name,
                status="not_configured",
                detail="Hosted API credentials/endpoint are not configured in server environment.",
                default_model=self.default_model or None,
                available_models=[],
            )
        return ProviderHealth(
            provider=self.provider_name,
            status="available",
            detail=f"Hosted provider configured for {self.base_url}.",
            default_model=self.default_model,
            available_models=[self.default_model],
        )

    def _chat_completion(
        self,
        prompt: str,
        *,
        system_prompt: str,
        model: str | None,
        json_mode: bool,
    ) -> str:
        if not self.is_configured:
            raise AIProviderError(
                "ai_provider_not_configured",
                "Hosted AI provider is not configured. Set RESEARCHPILOT_HOSTED_API_BASE_URL, "
                "RESEARCHPILOT_HOSTED_API_KEY, and RESEARCHPILOT_HOSTED_MODEL in backend .env.",
                503,
            )

        target_model = (model or self.default_model).strip()
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        body: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": 0.1,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        req = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        t0 = time.monotonic()
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read())
        except HTTPError as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_provider_error",
                f"Hosted AI provider returned HTTP {exc.code}.",
                503,
            ) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_provider_unavailable",
                f"Hosted AI provider could not be reached: {exc}",
                503,
            ) from exc

        elapsed_ms = (time.monotonic() - t0) * 1000.0
        choices = payload.get("choices", [])
        if not choices or not isinstance(choices, list):
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="empty",
                latency_ms=elapsed_ms,
            )
            raise AIProviderError("ai_malformed_output", "Hosted provider returned no choices.", 502)
        content = choices[0].get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="empty",
                latency_ms=elapsed_ms,
            )
            raise AIProviderError("ai_empty_response", "Hosted provider returned empty content.", 502)
        usage = payload.get("usage") or {}
        record_inference(
            provider=self.provider_name,
            model=target_model,
            operation="generate_structured" if json_mode else "generate",
            status="ok",
            latency_ms=elapsed_ms,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        return content

    def generate(self, prompt: str, *, system_prompt: str = "", model: str | None = None) -> str:
        return self._chat_completion(
            prompt, system_prompt=system_prompt, model=model, json_mode=False
        )

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        raw = self._chat_completion(
            prompt, system_prompt=system_prompt, model=model, json_mode=True
        )
        return extract_json_object(raw)
