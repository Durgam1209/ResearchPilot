from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    database: Literal["connected", "error"]
    timestamp: datetime


class QueueStats(BaseModel):
    queued: int
    running: int
    completed: int
    failed: int


class SystemStatusResponse(BaseModel):
    app_name: str
    version: str
    environment: str
    data_dir: str
    database_status: Literal["connected", "error"]
    worker_queue: QueueStats
    ai_provider_status: str
    pdf_pipeline_status: str
    timestamp: datetime


class InferenceCallSample(BaseModel):
    provider: str
    model: str
    operation: str
    status: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    tokens_per_second: float | None = None
    load_duration_ms: float | None = None
    ttft_ms: float | None = None
    prompt_eval_ms: float | None = None
    eval_ms: float | None = None
    timestamp: datetime


class OllamaRunnerProcess(BaseModel):
    name: str
    size_mb: float
    vram_mb: float
    processor_mode: str


class InferenceTelemetryResponse(BaseModel):
    ollama_url: str
    ollama_model: str
    ollama_embed_model: str
    ollama_num_ctx: int
    ollama_num_predict: int
    ollama_keep_alive: str
    ai_timeout_seconds: float
    active_runners: list[OllamaRunnerProcess]
    total_calls: int
    error_count: int
    total_prompt_tokens: int
    total_completion_tokens: int
    avg_latency_ms: float
    avg_tokens_per_second: float | None = None
    avg_retrieval_ms: float | None = None
    avg_embedding_ms: float | None = None
    memory_available_mb: float | None = None
    swap_used_mb: float | None = None
    recent_calls: list[InferenceCallSample]
