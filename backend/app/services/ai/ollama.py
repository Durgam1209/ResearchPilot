from collections.abc import Callable
import json
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.services.ai.base import AIProvider, AIProviderError, ProviderHealth
from app.services.ai.telemetry import record_embedding_latency, record_inference

# Serialize local Ollama requests so overlapping UI actions queue cleanly
# before their HTTP read timeout starts ticking.
_OLLAMA_REQUEST_LOCK = threading.Lock()


def _repair_json_syntax(text: str) -> str:
    """Repair common LLM JSON slips (trailing commas, missing commas between items) outside strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    escaped = False
    last_val_end = False

    def _next_non_ws(pos: int) -> str:
        while pos < n and text[pos].isspace():
            pos += 1
        return text[pos] if pos < n else ""

    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
                last_val_end = True
            i += 1
            continue

        if ch.isspace():
            out.append(ch)
            i += 1
            continue

        if ch == ",":
            nxt = _next_non_ws(i + 1)
            if nxt in ("}", "]"):
                # Drop trailing comma before closing brace/bracket
                i += 1
                last_val_end = False
                continue
            out.append(ch)
            i += 1
            last_val_end = False
            continue

        if last_val_end and ch in ('"', "{", "["):
            out.append(",")

        if ch == '"':
            in_string = True
            last_val_end = False
            out.append(ch)
            i += 1
            continue

        out.append(ch)
        if ch in ("}", "]"):
            last_val_end = True
        elif ch in ("{", "[", ":"):
            last_val_end = False
        elif text.startswith("true", i):
            out.extend("rue")
            i += 3
            last_val_end = True
        elif text.startswith("false", i):
            out.extend("alse")
            i += 4
            last_val_end = True
        elif text.startswith("null", i):
            out.extend("ull")
            i += 3
            last_val_end = True
        elif ch.isdigit():
            nxt = text[i + 1] if i + 1 < n else ""
            last_val_end = not (nxt.isdigit() or nxt in ".eE+-")
        else:
            last_val_end = False
        i += 1

    return "".join(out)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating markdown fences and minor delimiter slips."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    candidates = [cleaned]
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    candidates.extend(_repair_json_syntax(c) for c in list(candidates))

    last_exc: json.JSONDecodeError | None = None
    parsed: Any = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            break
        except json.JSONDecodeError as exc:
            last_exc = exc
    else:
        if last_exc is not None and start != -1 and end > start:
            raise AIProviderError(
                "ai_malformed_output",
                f"Model did not return valid JSON output: {last_exc}",
                502,
            ) from last_exc
        raise AIProviderError(
            "ai_malformed_output",
            "Model did not return a JSON object.",
            502,
        )

    if not isinstance(parsed, dict):
        raise AIProviderError("ai_malformed_output", "Model response must be a JSON object.", 502)
    return parsed


class OllamaProvider(AIProvider):
    provider_name = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.ollama_url.rstrip("/")
        self.default_model = settings.ollama_model
        self.default_embed_model = settings.ollama_embed_model
        self.default_num_ctx = settings.ollama_num_ctx
        self.default_num_predict = settings.ollama_num_predict
        self.keep_alive = settings.ollama_keep_alive
        self.num_thread = settings.ollama_num_thread
        self.timeout = settings.ai_timeout_seconds

    def health_check(self) -> ProviderHealth:
        req = Request(f"{self.base_url}/api/tags", method="GET")
        try:
            with urlopen(req, timeout=2.5) as resp:
                payload = json.loads(resp.read())
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            return ProviderHealth(
                provider=self.provider_name,
                status="unavailable",
                detail=f"Local Ollama service at {self.base_url} is unreachable ({exc}).",
                default_model=self.default_model,
                available_models=[],
            )

        models = [
            str(item.get("name"))
            for item in payload.get("models", [])
            if isinstance(item, dict) and item.get("name")
        ]
        return ProviderHealth(
            provider=self.provider_name,
            status="available",
            detail=f"Connected to local Ollama at {self.base_url}.",
            default_model=self.default_model,
            available_models=models,
        )

    def _evict_competing_models(self, keep_model: str) -> None:
        """Unload other models currently resident in tight host RAM before loading target_model."""
        try:
            ps_req = Request(f"{self.base_url}/api/ps", method="GET")
            with urlopen(ps_req, timeout=0.6) as resp:
                ps_data = json.loads(resp.read())
        except Exception:
            return
        models = ps_data.get("models") if isinstance(ps_data, dict) else None
        if not isinstance(models, list):
            return
        for item in models:
            if not isinstance(item, dict):
                continue
            loaded_name = str(item.get("name") or item.get("model") or "").strip()
            if loaded_name and loaded_name != keep_model:
                try:
                    evict_req = Request(
                        f"{self.base_url}/api/generate",
                        data=json.dumps({"model": loaded_name, "keep_alive": 0}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlopen(evict_req, timeout=1.5):
                        pass
                except Exception:
                    pass

    def _post_generate(
        self,
        prompt: str,
        *,
        system_prompt: str,
        model: str | None,
        json_mode: bool,
        num_ctx: int | None = None,
        num_predict: int | None = None,
        temperature: float | None = None,
        repeat_penalty: float | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        target_model = (model or self.default_model).strip()
        options: dict[str, Any] = {
            "num_ctx": num_ctx or self.default_num_ctx,
            "num_predict": num_predict or self.default_num_predict,
        }
        if self.num_thread is not None:
            options["num_thread"] = self.num_thread
        if temperature is not None:
            options["temperature"] = temperature
        if repeat_penalty is not None:
            options["repeat_penalty"] = repeat_penalty
        body: dict[str, Any] = {
            "model": target_model,
            "prompt": prompt,
            "stream": True,
            "keep_alive": self.keep_alive,
            "options": options,
        }
        if system_prompt:
            body["system"] = system_prompt
        if json_mode:
            body["format"] = "json"

        req = Request(
            f"{self.base_url}/api/generate",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.monotonic()
        ttft_ms: float | None = None
        chunks: list[str] = []
        payload: dict[str, Any] = {}
        try:
            with _OLLAMA_REQUEST_LOCK:
                self._evict_competing_models(target_model)
                with urlopen(req, timeout=self.timeout) as resp:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        if not isinstance(obj, dict):
                            continue
                        piece = obj.get("response")
                        if isinstance(piece, str) and piece:
                            if ttft_ms is None:
                                ttft_ms = (time.monotonic() - t0) * 1000.0
                            chunks.append(piece)
                            if on_token is not None:
                                on_token(piece)
                        if obj.get("done") or "eval_count" in obj:
                            payload = obj
        except HTTPError as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise AIProviderError(
                "ai_provider_error",
                f"Ollama returned HTTP {exc.code} for model '{target_model}': {detail}",
                503,
            ) from exc
        except TimeoutError as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="timeout",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_provider_timeout",
                f"Local Ollama model '{target_model}' timed out after {int(self.timeout)}s "
                f"while generating a response. Try a smaller model (e.g., llama3.2:1b) or "
                f"increase RESEARCHPILOT_AI_TIMEOUT_SECONDS.",
                504,
            ) from exc
        except (URLError, OSError, json.JSONDecodeError) as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_provider_unavailable",
                f"Local Ollama provider at {self.base_url} could not be reached: {exc}",
                503,
            ) from exc

        elapsed_ms = (time.monotonic() - t0) * 1000.0
        result = "".join(chunks) if chunks else payload.get("response")
        if not isinstance(result, str) or not result.strip():
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="generate_structured" if json_mode else "generate",
                status="empty",
                latency_ms=elapsed_ms,
            )
            raise AIProviderError(
                "ai_empty_response",
                f"Ollama model '{target_model}' returned an empty response.",
                502,
            )

        record_inference(
            provider=self.provider_name,
            model=target_model,
            operation="generate_structured" if json_mode else "generate",
            status="ok",
            latency_ms=elapsed_ms,
            prompt_tokens=int(payload.get("prompt_eval_count") or 0),
            completion_tokens=int(payload.get("eval_count") or 0),
            eval_duration_ns=int(payload.get("eval_duration") or 0) or None,
            load_duration_ns=int(payload.get("load_duration") or 0) or None,
            prompt_eval_duration_ns=int(payload.get("prompt_eval_duration") or 0) or None,
            ttft_ms=ttft_ms if ttft_ms is not None else elapsed_ms,
        )
        return result

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        return self._post_generate(
            prompt, system_prompt=system_prompt, model=model, json_mode=False, on_token=on_token
        )

    def generate_structured(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> dict[str, Any]:
        raw = self._post_generate(
            prompt,
            system_prompt=system_prompt,
            model=model,
            json_mode=True,
            num_ctx=self.default_num_ctx,
            num_predict=self.default_num_predict,
            temperature=0.2,
            repeat_penalty=1.08,
        )
        try:
            return extract_json_object(raw)
        except AIProviderError as exc:
            if exc.code != "ai_malformed_output":
                raise
            # One deterministic retry on malformed/truncated local JSON output.
            retry_raw = self._post_generate(
                prompt,
                system_prompt=system_prompt,
                model=model,
                json_mode=True,
                num_ctx=self.default_num_ctx,
                num_predict=self.default_num_predict,
                temperature=0.0,
                repeat_penalty=1.08,
            )
            return extract_json_object(retry_raw)

    def embed(self, texts: list[str], *, model: str | None = None) -> list[list[float]]:
        if not texts:
            return []
        target_model = (model or self.default_embed_model).strip()
        # Unload embedding weights quickly after a batch so they don't compete in tight host RAM.
        body = {"model": target_model, "input": texts, "keep_alive": "30s"}
        req = Request(
            f"{self.base_url}/api/embed",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.monotonic()
        try:
            with _OLLAMA_REQUEST_LOCK:
                with urlopen(req, timeout=min(self.timeout, 30.0)) as resp:
                    payload = json.loads(resp.read())
        except HTTPError as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="embed",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise AIProviderError(
                "ai_provider_error",
                f"Ollama embed returned HTTP {exc.code} for model '{target_model}': {detail}",
                503,
            ) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="embed",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_provider_unavailable",
                f"Local Ollama embeddings at {self.base_url} unavailable: {exc}",
                503,
            ) from exc

        embeddings = payload.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            record_inference(
                provider=self.provider_name,
                model=target_model,
                operation="embed",
                status="error",
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )
            raise AIProviderError(
                "ai_malformed_output",
                "Ollama embed returned unexpected embeddings payload.",
                502,
            )
        embed_elapsed_ms = (time.monotonic() - t0) * 1000.0
        record_embedding_latency(embed_elapsed_ms)
        record_inference(
            provider=self.provider_name,
            model=target_model,
            operation="embed",
            status="ok",
            latency_ms=embed_elapsed_ms,
            prompt_tokens=int(payload.get("prompt_eval_count") or 0),
            load_duration_ns=int(payload.get("load_duration") or 0) or None,
        )
        return [[float(x) for x in vec] for vec in embeddings]
