from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
import shutil
import threading
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from app.db.base import utc_now

_TELEMETRY_LOCK = threading.Lock()
_RECENT_CALLS: deque["InferenceRecord"] = deque(maxlen=100)
_RECENT_RETRIEVALS_MS: deque[float] = deque(maxlen=100)
_RECENT_EMBEDDINGS_MS: deque[float] = deque(maxlen=100)
_TOTAL_CALLS = 0
_ERROR_COUNT = 0
_TOTAL_PROMPT_TOKENS = 0
_TOTAL_COMPLETION_TOKENS = 0
_TOTAL_LATENCY_MS = 0.0


@dataclass(frozen=True)
class InferenceRecord:
    provider: str
    model: str
    operation: str
    status: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    tokens_per_second: float | None
    timestamp: datetime
    load_duration_ms: float | None = None
    ttft_ms: float | None = None
    prompt_eval_ms: float | None = None
    eval_ms: float | None = None


def _read_linux_memory_mb() -> tuple[float | None, float | None]:
    try:
        info: dict[str, int] = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if ":" not in line:
                    continue
                k, val = line.split(":", 1)
                parts = val.strip().split()
                if parts and parts[0].isdigit():
                    info[k] = int(parts[0])
        avail_kb = info.get("MemAvailable")
        swap_total = info.get("SwapTotal", 0)
        swap_free = info.get("SwapFree", 0)
        avail_mb = round(avail_kb / 1024.0, 1) if avail_kb is not None else None
        swap_used_mb = round(max(0, swap_total - swap_free) / 1024.0, 1) if "SwapTotal" in info else None
        return avail_mb, swap_used_mb
    except OSError:
        return None, None


def _host_has_cuda_device() -> bool:
    return bool(
        os.path.exists("/dev/nvidia0")
        or shutil.which("nvidia-smi") is not None
    )


def record_retrieval_latency(latency_ms: float) -> None:
    with _TELEMETRY_LOCK:
        _RECENT_RETRIEVALS_MS.appendleft(round(max(0.0, latency_ms), 1))


def record_embedding_latency(latency_ms: float) -> None:
    with _TELEMETRY_LOCK:
        _RECENT_EMBEDDINGS_MS.appendleft(round(max(0.0, latency_ms), 1))


def record_inference(
    *,
    provider: str,
    model: str,
    operation: str,
    status: str,
    latency_ms: float,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    eval_duration_ns: int | None = None,
    load_duration_ns: int | None = None,
    prompt_eval_duration_ns: int | None = None,
    ttft_ms: float | None = None,
) -> None:
    """Record a provider generation/embedding call into rolling inference telemetry."""
    global _TOTAL_CALLS, _ERROR_COUNT, _TOTAL_PROMPT_TOKENS, _TOTAL_COMPLETION_TOKENS, _TOTAL_LATENCY_MS

    tps: float | None = None
    if completion_tokens > 0:
        if eval_duration_ns and eval_duration_ns > 0:
            tps = round(completion_tokens / (eval_duration_ns / 1_000_000_000.0), 2)
        elif latency_ms > 0:
            tps = round(completion_tokens / (latency_ms / 1000.0), 2)

    rec = InferenceRecord(
        provider=provider,
        model=model,
        operation=operation,
        status=status,
        latency_ms=round(latency_ms, 1),
        prompt_tokens=max(0, int(prompt_tokens)),
        completion_tokens=max(0, int(completion_tokens)),
        tokens_per_second=tps,
        timestamp=utc_now(),
        load_duration_ms=round(load_duration_ns / 1_000_000.0, 1) if load_duration_ns else None,
        ttft_ms=round(ttft_ms, 1) if ttft_ms is not None else None,
        prompt_eval_ms=round(prompt_eval_duration_ns / 1_000_000.0, 1) if prompt_eval_duration_ns else None,
        eval_ms=round(eval_duration_ns / 1_000_000.0, 1) if eval_duration_ns else None,
    )
    with _TELEMETRY_LOCK:
        _RECENT_CALLS.appendleft(rec)
        _TOTAL_CALLS += 1
        if status != "ok":
            _ERROR_COUNT += 1
        _TOTAL_PROMPT_TOKENS += rec.prompt_tokens
        _TOTAL_COMPLETION_TOKENS += rec.completion_tokens
        _TOTAL_LATENCY_MS += rec.latency_ms


def clear_inference_telemetry() -> None:
    """Reset rolling inference telemetry counters (primarily for tests)."""
    global _TOTAL_CALLS, _ERROR_COUNT, _TOTAL_PROMPT_TOKENS, _TOTAL_COMPLETION_TOKENS, _TOTAL_LATENCY_MS
    with _TELEMETRY_LOCK:
        _RECENT_CALLS.clear()
        _RECENT_RETRIEVALS_MS.clear()
        _RECENT_EMBEDDINGS_MS.clear()
        _TOTAL_CALLS = 0
        _ERROR_COUNT = 0
        _TOTAL_PROMPT_TOKENS = 0
        _TOTAL_COMPLETION_TOKENS = 0
        _TOTAL_LATENCY_MS = 0.0


def probe_ollama_active_runners(ollama_url: str) -> list[dict[str, Any]]:
    """Query Ollama `/api/ps` to see loaded models and truthful CPU vs CUDA VRAM placement."""
    req = Request(f"{ollama_url.rstrip('/')}/api/ps", method="GET")
    try:
        with urlopen(req, timeout=1.5) as resp:
            payload = json.loads(resp.read())
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []

    is_local_host = any(h in ollama_url for h in ("127.0.0.1", "localhost"))
    cuda_visible = _host_has_cuda_device()
    runners: list[dict[str, Any]] = []
    for item in payload.get("models") or []:
        if not isinstance(item, dict):
            continue
        size_bytes = int(item.get("size") or 0)
        vram_bytes = int(item.get("size_vram") or 0)
        if vram_bytes == 0:
            mode = "CPU"
        elif is_local_host and not cuda_visible:
            # Ollama under WSL2 without CUDA can report unified host RAM under size_vram
            mode = "CPU (Unified Host RAM)"
        elif size_bytes > 0 and vram_bytes >= size_bytes:
            mode = "GPU"
        else:
            mode = "Hybrid (GPU+CPU)"
        runners.append(
            {
                "name": str(item.get("name") or item.get("model") or "unknown"),
                "size_mb": round(size_bytes / (1024 * 1024), 1),
                "vram_mb": round(vram_bytes / (1024 * 1024), 1),
                "processor_mode": mode,
            }
        )
    return runners


def get_inference_telemetry_summary() -> dict[str, Any]:
    mem_avail_mb, swap_used_mb = _read_linux_memory_mb()
    with _TELEMETRY_LOCK:
        recent = [asdict(item) for item in list(_RECENT_CALLS)[:15]]
        avg_latency = round(_TOTAL_LATENCY_MS / _TOTAL_CALLS, 1) if _TOTAL_CALLS else 0.0
        tps_samples = [r["tokens_per_second"] for r in recent if r["tokens_per_second"] is not None]
        avg_tps = round(sum(tps_samples) / len(tps_samples), 2) if tps_samples else None
        avg_retrieval_ms = (
            round(sum(_RECENT_RETRIEVALS_MS) / len(_RECENT_RETRIEVALS_MS), 1)
            if _RECENT_RETRIEVALS_MS
            else None
        )
        avg_embedding_ms = (
            round(sum(_RECENT_EMBEDDINGS_MS) / len(_RECENT_EMBEDDINGS_MS), 1)
            if _RECENT_EMBEDDINGS_MS
            else None
        )
        return {
            "total_calls": _TOTAL_CALLS,
            "error_count": _ERROR_COUNT,
            "total_prompt_tokens": _TOTAL_PROMPT_TOKENS,
            "total_completion_tokens": _TOTAL_COMPLETION_TOKENS,
            "avg_latency_ms": avg_latency,
            "avg_tokens_per_second": avg_tps,
            "avg_retrieval_ms": avg_retrieval_ms,
            "avg_embedding_ms": avg_embedding_ms,
            "memory_available_mb": mem_avail_mb,
            "swap_used_mb": swap_used_mb,
            "recent_calls": recent,
        }
