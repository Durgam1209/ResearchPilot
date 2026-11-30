from datetime import datetime
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DatasetFormat = Literal["csv", "tsv", "json"]
ExperimentStatus = Literal["planned", "running", "completed", "failed", "cancelled"]
RunStatus = Literal["running", "completed", "failed", "cancelled"]
ArtifactKind = Literal["weights", "plot", "predictions", "log", "other"]
StatisticalTestType = Literal["descriptive", "welch_t", "pearson_correlation"]


class DatasetColumnProfile(BaseModel):
    name: str
    inferred_type: Literal["numeric", "boolean", "text", "empty"]
    non_null_count: int
    missing_count: int
    unique_count: int
    mean: float | None = None
    std: float | None = None
    min: float | None = None
    median: float | None = None
    max: float | None = None
    sample_values: list[str] = Field(default_factory=list)


class DatasetAssociatedExperiment(BaseModel):
    id: str
    name: str
    status: ExperimentStatus
    run_count: int


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    name: str
    description: str | None = None
    original_filename: str
    file_format: DatasetFormat
    file_size: int
    row_count: int
    column_count: int
    source_url: str | None = None
    license: str | None = None
    schema_columns: list[DatasetColumnProfile] = Field(default_factory=list)
    associated_experiments: list[DatasetAssociatedExperiment] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DatasetListResponse(BaseModel):
    items: list[DatasetResponse]
    total: int


class DatasetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    source_url: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=255)


class DatasetRowsResponse(BaseModel):
    dataset_id: str
    columns: list[str]
    rows: list[dict[str, str | None]]
    offset: int
    limit: int
    total_rows: int


class ExperimentMetricPointInput(BaseModel):
    metric_name: str = Field(min_length=1, max_length=128)
    metric_value: float
    step: int | None = Field(default=None, ge=0)

    @field_validator("metric_value")
    @classmethod
    def _ensure_finite_metric(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("metric_value must be a finite number.")
        return value


class ExperimentMetricBatchCreate(BaseModel):
    metrics: list[ExperimentMetricPointInput] = Field(min_length=1, max_length=500)


class ExperimentMetricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    metric_name: str
    metric_value: float
    step: int | None = None
    recorded_at: datetime


class ExperimentArtifactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    filename: str
    mime_type: str
    file_size: int
    kind: ArtifactKind
    created_at: datetime


class ExperimentRunCreate(BaseModel):
    execution_provider: str = Field(default="external_recorded", min_length=1, max_length=64)
    status: RunStatus = "completed"
    notes: str | None = Field(default=None, max_length=5000)
    metrics: list[ExperimentMetricPointInput] = Field(default_factory=list)


class ExperimentRunUpdate(BaseModel):
    status: RunStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)


class ExperimentRunResponse(BaseModel):
    id: str
    experiment_id: str
    run_number: int
    execution_provider: str
    is_externally_recorded: bool
    status: RunStatus
    notes: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime
    metrics: list[ExperimentMetricResponse] = Field(default_factory=list)
    artifacts: list[ExperimentArtifactResponse] = Field(default_factory=list)


class ExperimentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    hypothesis: str | None = Field(default=None, max_length=5000)
    objective: str | None = Field(default=None, max_length=5000)
    dataset_id: str | None = None
    configuration: dict[str, Any] = Field(default_factory=dict)
    code_version: str | None = Field(default=None, max_length=128)


class ExperimentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    hypothesis: str | None = Field(default=None, max_length=5000)
    objective: str | None = Field(default=None, max_length=5000)
    dataset_id: str | None = None
    configuration: dict[str, Any] | None = None
    code_version: str | None = Field(default=None, max_length=128)
    status: ExperimentStatus | None = None


class ExperimentResponse(BaseModel):
    id: str
    project_id: str
    dataset_id: str | None = None
    dataset_name: str | None = None
    name: str
    hypothesis: str | None = None
    objective: str | None = None
    configuration: dict[str, Any]
    code_version: str | None = None
    status: ExperimentStatus
    has_executed_runs: bool
    run_count: int
    latest_metrics: dict[str, float] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ExperimentDetailResponse(ExperimentResponse):
    runs: list[ExperimentRunResponse] = Field(default_factory=list)


class ExperimentListResponse(BaseModel):
    items: list[ExperimentResponse]
    total: int


class ResultsMetricSeriesPoint(BaseModel):
    experiment_id: str
    experiment_name: str
    dataset_id: str | None = None
    dataset_name: str | None = None
    run_id: str
    run_number: int
    run_status: RunStatus
    metric_name: str
    metric_value: float
    step: int | None = None
    recorded_at: datetime


class ResultsSummaryResponse(BaseModel):
    project_id: str
    metric_names: list[str]
    points: list[ResultsMetricSeriesPoint]


class StatisticalAnalysisRequest(BaseModel):
    test_type: StatisticalTestType
    metric_name: str = Field(min_length=1, max_length=128)
    secondary_metric_name: str | None = Field(default=None, max_length=128)
    group_a_run_ids: list[str] = Field(min_length=1)
    group_b_run_ids: list[str] = Field(default_factory=list)


class StatisticalAnalysisResponse(BaseModel):
    test_type: StatisticalTestType
    metric_name: str
    secondary_metric_name: str | None = None
    sample_sizes: dict[str, int]
    statistics: dict[str, float | None]
    summary: str
    assumptions: list[str]
    warnings: list[str] = Field(default_factory=list)


class ResearchFindingCreate(BaseModel):
    experiment_id: str
    run_ids: list[str] = Field(default_factory=list)
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=10000)
    assumptions: str | None = Field(default=None, max_length=5000)
    limitations: str | None = Field(default=None, max_length=5000)
    statistical_test: dict[str, Any] | None = None
    save_as_note: bool = False


class ResearchFindingResponse(BaseModel):
    id: str
    project_id: str
    experiment_id: str
    experiment_name: str
    dataset_id: str | None = None
    dataset_name: str | None = None
    run_ids: list[str]
    title: str
    summary: str
    assumptions: str | None = None
    limitations: str | None = None
    statistical_test: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ResearchFindingListResponse(BaseModel):
    items: list[ResearchFindingResponse]
    total: int
