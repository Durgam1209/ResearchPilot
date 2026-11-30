from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.release3 import (
    ArtifactKind,
    DatasetListResponse,
    DatasetResponse,
    DatasetRowsResponse,
    DatasetUpdate,
    ExperimentArtifactResponse,
    ExperimentCreate,
    ExperimentDetailResponse,
    ExperimentListResponse,
    ExperimentMetricBatchCreate,
    ExperimentRunCreate,
    ExperimentRunResponse,
    ExperimentRunUpdate,
    ExperimentUpdate,
    ResearchFindingCreate,
    ResearchFindingListResponse,
    ResearchFindingResponse,
    ResultsSummaryResponse,
    StatisticalAnalysisRequest,
    StatisticalAnalysisResponse,
)
from app.services import datasets as dataset_service
from app.services import experiments as experiment_service

router = APIRouter(tags=["research-studio-r3"])


def _get_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


@router.get("/projects/{project_id}/datasets", response_model=DatasetListResponse)
def list_datasets_endpoint(project_id: str, db: Session = Depends(get_db)) -> DatasetListResponse:
    items = dataset_service.list_datasets(db, project_id)
    return DatasetListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/datasets",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_dataset_endpoint(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
    license: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> DatasetResponse:
    content = await file.read()
    return dataset_service.upload_dataset(
        db,
        _get_settings(request),
        project_id,
        filename=file.filename or "dataset.csv",
        content=content,
        name=name,
        description=description,
        source_url=source_url,
        license_name=license,
    )


@router.get("/datasets/{dataset_id}", response_model=DatasetResponse)
def get_dataset_endpoint(dataset_id: str, db: Session = Depends(get_db)) -> DatasetResponse:
    return dataset_service.get_dataset_detail(db, dataset_id)


@router.patch("/datasets/{dataset_id}", response_model=DatasetResponse)
def update_dataset_endpoint(
    dataset_id: str, payload: DatasetUpdate, db: Session = Depends(get_db)
) -> DatasetResponse:
    return dataset_service.update_dataset(db, dataset_id, payload)


@router.get("/datasets/{dataset_id}/rows", response_model=DatasetRowsResponse)
def get_dataset_rows_endpoint(
    dataset_id: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
) -> DatasetRowsResponse:
    return dataset_service.get_dataset_rows(
        db, _get_settings(request), dataset_id, offset=offset, limit=limit
    )


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset_endpoint(
    dataset_id: str, request: Request, db: Session = Depends(get_db)
) -> Response:
    dataset_service.delete_dataset(db, _get_settings(request), dataset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/experiments", response_model=ExperimentListResponse)
def list_experiments_endpoint(
    project_id: str, db: Session = Depends(get_db)
) -> ExperimentListResponse:
    items = experiment_service.list_experiments(db, project_id)
    return ExperimentListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/experiments",
    response_model=ExperimentDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_experiment_endpoint(
    project_id: str, payload: ExperimentCreate, db: Session = Depends(get_db)
) -> ExperimentDetailResponse:
    return experiment_service.create_experiment(db, project_id, payload)


@router.get("/experiments/{experiment_id}", response_model=ExperimentDetailResponse)
def get_experiment_endpoint(
    experiment_id: str, db: Session = Depends(get_db)
) -> ExperimentDetailResponse:
    return experiment_service.get_experiment_detail(db, experiment_id)


@router.patch("/experiments/{experiment_id}", response_model=ExperimentDetailResponse)
def update_experiment_endpoint(
    experiment_id: str, payload: ExperimentUpdate, db: Session = Depends(get_db)
) -> ExperimentDetailResponse:
    return experiment_service.update_experiment(db, experiment_id, payload)


@router.delete("/experiments/{experiment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_experiment_endpoint(
    experiment_id: str, request: Request, db: Session = Depends(get_db)
) -> Response:
    experiment_service.delete_experiment(db, _get_settings(request), experiment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/experiments/{experiment_id}/runs",
    response_model=ExperimentRunResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_run_endpoint(
    experiment_id: str, payload: ExperimentRunCreate, db: Session = Depends(get_db)
) -> ExperimentRunResponse:
    return experiment_service.create_run(db, experiment_id, payload)


@router.patch("/runs/{run_id}", response_model=ExperimentRunResponse)
def update_run_endpoint(
    run_id: str, payload: ExperimentRunUpdate, db: Session = Depends(get_db)
) -> ExperimentRunResponse:
    return experiment_service.update_run(db, run_id, payload)


@router.post(
    "/runs/{run_id}/metrics",
    response_model=ExperimentRunResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_run_metrics_endpoint(
    run_id: str, payload: ExperimentMetricBatchCreate, db: Session = Depends(get_db)
) -> ExperimentRunResponse:
    return experiment_service.record_metrics(db, run_id, payload.metrics)


@router.post(
    "/runs/{run_id}/artifacts",
    response_model=ExperimentArtifactResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_run_artifact_endpoint(
    run_id: str,
    request: Request,
    file: UploadFile = File(...),
    kind: ArtifactKind = Form(default="other"),
    db: Session = Depends(get_db),
) -> ExperimentArtifactResponse:
    content = await file.read()
    return experiment_service.upload_artifact(
        db,
        _get_settings(request),
        run_id,
        filename=file.filename or "artifact.bin",
        mime_type=file.content_type or "application/octet-stream",
        content=content,
        kind=kind,
    )


@router.get("/artifacts/{artifact_id}/download")
def download_artifact_endpoint(
    artifact_id: str, request: Request, db: Session = Depends(get_db)
) -> FileResponse:
    record, path = experiment_service.get_artifact_download(db, _get_settings(request), artifact_id)
    return FileResponse(
        path=path,
        media_type=record.mime_type,
        filename=record.filename,
    )


@router.delete("/artifacts/{artifact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_artifact_endpoint(
    artifact_id: str, request: Request, db: Session = Depends(get_db)
) -> Response:
    experiment_service.delete_artifact(db, _get_settings(request), artifact_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/results/summary", response_model=ResultsSummaryResponse)
def get_results_summary_endpoint(
    project_id: str,
    experiment_ids: list[str] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ResultsSummaryResponse:
    return experiment_service.get_results_summary(db, project_id, experiment_ids)


@router.post("/projects/{project_id}/results/analyze", response_model=StatisticalAnalysisResponse)
def analyze_results_endpoint(
    project_id: str, payload: StatisticalAnalysisRequest, db: Session = Depends(get_db)
) -> StatisticalAnalysisResponse:
    return experiment_service.run_statistical_analysis(db, project_id, payload)


@router.get("/projects/{project_id}/findings", response_model=ResearchFindingListResponse)
def list_findings_endpoint(
    project_id: str, db: Session = Depends(get_db)
) -> ResearchFindingListResponse:
    items = experiment_service.list_findings(db, project_id)
    return ResearchFindingListResponse(items=items, total=len(items))


@router.post(
    "/projects/{project_id}/findings",
    response_model=ResearchFindingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_finding_endpoint(
    project_id: str, payload: ResearchFindingCreate, db: Session = Depends(get_db)
) -> ResearchFindingResponse:
    return experiment_service.create_finding(db, project_id, payload)


@router.delete("/findings/{finding_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_finding_endpoint(finding_id: str, db: Session = Depends(get_db)) -> Response:
    experiment_service.delete_finding(db, finding_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
