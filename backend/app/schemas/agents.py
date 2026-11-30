from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

WorkflowType = Literal[
    "single_paper_qa",
    "multi_paper_synthesis",
    "paper_comparison",
    "research_gap_discovery",
    "literature_review_draft",
    "studio_advisory",
]

AgentName = Literal[
    "literature_discovery",
    "paper_analyst",
    "comparison",
    "research_gap",
    "reviewer",
    "writing",
    "dataset",
    "experiment",
    "analysis",
]

AgentRunStatus = Literal[
    "queued", "running", "waiting_for_approval", "completed", "failed", "cancelled"
]
AgentTaskStatus = Literal["pending", "running", "completed", "failed", "cancelled"]
ValidationStatus = Literal["pending", "passed", "needs_review", "failed"]


class AgentPlanStep(BaseModel):
    step: int
    agent: AgentName
    title: str
    depends_on: list[int] = Field(default_factory=list)


class AgentTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    project_id: str
    agent_name: AgentName
    title: str
    task_order: int
    depends_on: list[str]
    target_document_id: str | None = None
    input_data: dict[str, Any]
    output_data: dict[str, Any] | None = None
    evidence: list[dict[str, Any]]
    status: AgentTaskStatus
    attempts: int
    max_attempts: int
    error_message: str | None = None
    elapsed_ms: float | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AgentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    task_id: str | None = None
    event_type: str
    agent_name: str | None = None
    summary: str
    payload: dict[str, Any]
    created_at: datetime


class AgentRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    workflow_type: WorkflowType
    request_text: str
    scope: dict[str, Any]
    plan: list[AgentPlanStep]
    status: AgentRunStatus
    validation_status: ValidationStatus
    provider: str
    model: str | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    task_count: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    current_stage: str | None = None
    elapsed_ms: float | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime


class AgentRunDetailResponse(AgentRunResponse):
    tasks: list[AgentTaskResponse] = Field(default_factory=list)
    events: list[AgentEventResponse] = Field(default_factory=list)


class AgentRunLogResponse(BaseModel):
    run_id: str
    workflow_type: WorkflowType
    status: AgentRunStatus
    current_stage: str | None = None
    elapsed_ms: float | None = None
    error_message: str | None = None
    log_lines: list[str] = Field(default_factory=list)
    events: list[AgentEventResponse] = Field(default_factory=list)


class AgentRunListResponse(BaseModel):
    items: list[AgentRunResponse]
    total: int


class AgentRunCreateRequest(BaseModel):
    workflow_type: WorkflowType
    request_text: str = Field(min_length=1, max_length=4000)
    document_ids: list[str] = Field(default_factory=list)
    dataset_ids: list[str] = Field(default_factory=list)
    experiment_ids: list[str] = Field(default_factory=list)
    primary_metric: str | None = Field(default=None, max_length=128)
    provider: Literal["ollama", "hosted"] | None = None
    model: str | None = None
    refresh_analysis: bool = False
    create_manuscript: bool = False
    manuscript_title: str | None = Field(default=None, max_length=300)
    execute_async: bool = False
    require_approval: bool = False


class LiteratureReviewDraftRequest(BaseModel):
    topic: str = Field(
        default="Synthesize project literature and verified experimental findings",
        min_length=1,
        max_length=2000,
    )
    document_ids: list[str] = Field(default_factory=list)
    manuscript_id: str | None = None
    title: str | None = Field(default=None, max_length=300)
    target_venue: str | None = Field(default=None, max_length=200)
    provider: Literal["ollama", "hosted"] | None = None
    model: str | None = None
