from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import new_uuid, utc_now
from app.models.annotation import Note
from app.models.research_studio import (
    Dataset,
    Experiment,
    ExperimentArtifact,
    ExperimentMetric,
    ExperimentRun,
    ResearchFinding,
)
from app.schemas.release3 import (
    ArtifactKind,
    ExperimentArtifactResponse,
    ExperimentCreate,
    ExperimentDetailResponse,
    ExperimentMetricPointInput,
    ExperimentMetricResponse,
    ExperimentResponse,
    ExperimentRunCreate,
    ExperimentRunResponse,
    ExperimentRunUpdate,
    ExperimentUpdate,
    ResearchFindingCreate,
    ResearchFindingResponse,
    ResultsMetricSeriesPoint,
    ResultsSummaryResponse,
    StatisticalAnalysisRequest,
    StatisticalAnalysisResponse,
)
from app.services.datasets import get_dataset_or_404
from app.services.projects import get_project_or_404
from app.services.statistics import (
    compute_descriptive_stats,
    compute_pearson_correlation,
    compute_welch_t_test,
)
from app.services.storage import (
    delete_artifact_file,
    delete_run_artifacts_dir,
    resolve_artifact_path,
    write_artifact_bytes,
)


def get_experiment_or_404(db: Session, experiment_id: str) -> Experiment:
    record = db.get(Experiment, experiment_id)
    if record is None:
        raise AppError("experiment_not_found", f"Experiment '{experiment_id}' was not found.", 404)
    return record


def get_run_or_404(db: Session, run_id: str) -> ExperimentRun:
    record = db.get(ExperimentRun, run_id)
    if record is None:
        raise AppError("run_not_found", f"Experiment run '{run_id}' was not found.", 404)
    return record


def _validate_dataset_in_project(db: Session, project_id: str, dataset_id: str | None) -> Dataset | None:
    if not dataset_id:
        return None
    dataset = get_dataset_or_404(db, dataset_id)
    if dataset.project_id != project_id:
        raise AppError(
            "dataset_project_mismatch",
            "Selected dataset does not belong to this project.",
            400,
        )
    return dataset


def _serialize_run(db: Session, run: ExperimentRun) -> ExperimentRunResponse:
    metrics = list(
        db.scalars(
            select(ExperimentMetric)
            .where(ExperimentMetric.run_id == run.id)
            .order_by(ExperimentMetric.metric_name.asc(), ExperimentMetric.step.asc(), ExperimentMetric.recorded_at.asc())
        )
    )
    artifacts = list(
        db.scalars(
            select(ExperimentArtifact)
            .where(ExperimentArtifact.run_id == run.id)
            .order_by(ExperimentArtifact.created_at.desc())
        )
    )
    return ExperimentRunResponse(
        id=run.id,
        experiment_id=run.experiment_id,
        run_number=run.run_number,
        execution_provider=run.execution_provider,
        is_externally_recorded=(run.execution_provider != "researchpilot_runner"),
        status=run.status,  # type: ignore[arg-type]
        notes=run.notes,
        started_at=run.started_at,
        finished_at=run.finished_at,
        created_at=run.created_at,
        metrics=[ExperimentMetricResponse.model_validate(m) for m in metrics],
        artifacts=[ExperimentArtifactResponse.model_validate(a) for a in artifacts],
    )


def _serialize_experiment(
    db: Session,
    exp: Experiment,
    *,
    dataset_name_map: dict[str, str] | None = None,
) -> ExperimentResponse:
    dataset_name: str | None = None
    if exp.dataset_id:
        if dataset_name_map and exp.dataset_id in dataset_name_map:
            dataset_name = dataset_name_map[exp.dataset_id]
        else:
            ds = db.get(Dataset, exp.dataset_id)
            dataset_name = ds.name if ds else None

    runs = list(
        db.scalars(
            select(ExperimentRun)
            .where(ExperimentRun.experiment_id == exp.id)
            .order_by(ExperimentRun.run_number.desc())
        )
    )
    latest_metrics: dict[str, float] = {}
    if runs:
        latest_run = runs[0]
        run_metrics = list(
            db.scalars(
                select(ExperimentMetric)
                .where(ExperimentMetric.run_id == latest_run.id)
                .order_by(ExperimentMetric.step.asc(), ExperimentMetric.recorded_at.asc())
            )
        )
        for m in run_metrics:
            latest_metrics[m.metric_name] = m.metric_value

    return ExperimentResponse(
        id=exp.id,
        project_id=exp.project_id,
        dataset_id=exp.dataset_id,
        dataset_name=dataset_name,
        name=exp.name,
        hypothesis=exp.hypothesis,
        objective=exp.objective,
        configuration=exp.configuration_json or {},
        code_version=exp.code_version,
        status=exp.status,  # type: ignore[arg-type]
        has_executed_runs=len(runs) > 0,
        run_count=len(runs),
        latest_metrics=latest_metrics,
        created_at=exp.created_at,
        updated_at=exp.updated_at,
    )


def _sync_experiment_status_from_runs(db: Session, exp: Experiment) -> None:
    runs = list(
        db.scalars(
            select(ExperimentRun)
            .where(ExperimentRun.experiment_id == exp.id)
            .order_by(ExperimentRun.run_number.desc())
        )
    )
    if not runs:
        if exp.status in ("completed", "failed", "running"):
            exp.status = "planned"
        return
    if any(r.status == "running" for r in runs):
        exp.status = "running"
    elif runs[0].status in ("completed", "failed", "cancelled"):
        exp.status = runs[0].status
    exp.updated_at = utc_now()


def list_experiments(db: Session, project_id: str) -> list[ExperimentResponse]:
    get_project_or_404(db, project_id)
    exps = list(
        db.scalars(
            select(Experiment)
            .where(Experiment.project_id == project_id)
            .order_by(Experiment.updated_at.desc())
        )
    )
    ds_ids = [e.dataset_id for e in exps if e.dataset_id]
    ds_names: dict[str, str] = {}
    if ds_ids:
        for ds in db.scalars(select(Dataset).where(Dataset.id.in_(ds_ids))):
            ds_names[ds.id] = ds.name
    return [_serialize_experiment(db, exp, dataset_name_map=ds_names) for exp in exps]


def create_experiment(db: Session, project_id: str, payload: ExperimentCreate) -> ExperimentDetailResponse:
    get_project_or_404(db, project_id)
    _validate_dataset_in_project(db, project_id, payload.dataset_id)
    now = utc_now()
    exp = Experiment(
        project_id=project_id,
        dataset_id=payload.dataset_id,
        name=payload.name.strip(),
        hypothesis=(payload.hypothesis or "").strip() or None,
        objective=(payload.objective or "").strip() or None,
        configuration_json=payload.configuration or {},
        code_version=(payload.code_version or "").strip() or None,
        status="planned",
        created_at=now,
        updated_at=now,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return get_experiment_detail(db, exp.id)


def get_experiment_detail(db: Session, experiment_id: str) -> ExperimentDetailResponse:
    exp = get_experiment_or_404(db, experiment_id)
    summary = _serialize_experiment(db, exp)
    runs = list(
        db.scalars(
            select(ExperimentRun)
            .where(ExperimentRun.experiment_id == exp.id)
            .order_by(ExperimentRun.run_number.desc())
        )
    )
    return ExperimentDetailResponse(
        **summary.model_dump(),
        runs=[_serialize_run(db, run) for run in runs],
    )


def update_experiment(db: Session, experiment_id: str, payload: ExperimentUpdate) -> ExperimentDetailResponse:
    exp = get_experiment_or_404(db, experiment_id)
    updates = payload.model_dump(exclude_unset=True)
    if "dataset_id" in updates:
        _validate_dataset_in_project(db, exp.project_id, updates["dataset_id"])
    if "status" in updates and updates["status"] in ("completed", "failed", "running"):
        run_count = db.scalar(
            select(func.count(ExperimentRun.id)).where(ExperimentRun.experiment_id == exp.id)
        ) or 0
        if run_count == 0:
            raise AppError(
                "no_recorded_runs",
                "A planned experiment cannot be displayed as running, completed, or failed without recorded execution runs.",
                409,
            )

    for key, value in updates.items():
        if key == "configuration":
            exp.configuration_json = value or {}
        elif key == "name":
            cleaned = (value or "").strip()
            if not cleaned:
                raise AppError("invalid_name", "Experiment name cannot be empty.", 400)
            exp.name = cleaned
        elif isinstance(value, str) and key in ("hypothesis", "objective", "code_version"):
            setattr(exp, key, value.strip() or None)
        else:
            setattr(exp, key, value)

    if updates:
        exp.updated_at = utc_now()
        db.commit()
        db.refresh(exp)
    return get_experiment_detail(db, exp.id)


def delete_experiment(db: Session, settings: Settings, experiment_id: str) -> None:
    exp = get_experiment_or_404(db, experiment_id)
    run_ids = list(
        db.scalars(select(ExperimentRun.id).where(ExperimentRun.experiment_id == exp.id))
    )
    db.delete(exp)
    db.commit()
    for rid in run_ids:
        delete_run_artifacts_dir(settings, rid)


def create_run(
    db: Session, experiment_id: str, payload: ExperimentRunCreate
) -> ExperimentRunResponse:
    exp = get_experiment_or_404(db, experiment_id)
    max_num = db.scalar(
        select(func.max(ExperimentRun.run_number)).where(ExperimentRun.experiment_id == exp.id)
    )
    next_num = int(max_num or 0) + 1
    now = utc_now()
    run = ExperimentRun(
        experiment_id=exp.id,
        run_number=next_num,
        execution_provider=payload.execution_provider.strip(),
        status=payload.status,
        notes=(payload.notes or "").strip() or None,
        started_at=now,
        finished_at=now if payload.status in ("completed", "failed", "cancelled") else None,
        created_at=now,
    )
    db.add(run)
    db.flush()

    for pt in payload.metrics:
        db.add(
            ExperimentMetric(
                run_id=run.id,
                metric_name=pt.metric_name.strip(),
                metric_value=pt.metric_value,
                step=pt.step,
                recorded_at=now,
            )
        )

    _sync_experiment_status_from_runs(db, exp)
    db.commit()
    db.refresh(run)
    return _serialize_run(db, run)


def update_run(db: Session, run_id: str, payload: ExperimentRunUpdate) -> ExperimentRunResponse:
    run = get_run_or_404(db, run_id)
    exp = get_experiment_or_404(db, run.experiment_id)
    updates = payload.model_dump(exclude_unset=True)
    if "status" in updates and updates["status"] is not None:
        run.status = updates["status"]
        if run.status in ("completed", "failed", "cancelled") and run.finished_at is None:
            run.finished_at = utc_now()
    if "notes" in updates:
        run.notes = (updates["notes"] or "").strip() or None

    _sync_experiment_status_from_runs(db, exp)
    db.commit()
    db.refresh(run)
    return _serialize_run(db, run)


def record_metrics(
    db: Session, run_id: str, metrics: list[ExperimentMetricPointInput]
) -> ExperimentRunResponse:
    run = get_run_or_404(db, run_id)
    exp = get_experiment_or_404(db, run.experiment_id)
    now = utc_now()
    for pt in metrics:
        db.add(
            ExperimentMetric(
                run_id=run.id,
                metric_name=pt.metric_name.strip(),
                metric_value=pt.metric_value,
                step=pt.step,
                recorded_at=now,
            )
        )
    exp.updated_at = now
    db.commit()
    db.refresh(run)
    return _serialize_run(db, run)


def upload_artifact(
    db: Session,
    settings: Settings,
    run_id: str,
    *,
    filename: str,
    mime_type: str,
    content: bytes,
    kind: ArtifactKind = "other",
) -> ExperimentArtifactResponse:
    run = get_run_or_404(db, run_id)
    if not content:
        raise AppError("empty_upload", "Uploaded artifact cannot be empty.", 400)
    if len(content) > settings.max_upload_bytes:
        raise AppError(
            "file_too_large",
            f"Artifact exceeds maximum size ({settings.max_upload_bytes} bytes).",
            413,
        )

    artifact_id = new_uuid()
    storage_path = write_artifact_bytes(settings, run.id, artifact_id, filename, content)
    record = ExperimentArtifact(
        id=artifact_id,
        run_id=run.id,
        filename=Path(filename).name[:255] or "artifact.bin",
        storage_path=storage_path,
        mime_type=mime_type or "application/octet-stream",
        file_size=len(content),
        kind=kind,
        created_at=utc_now(),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return ExperimentArtifactResponse.model_validate(record)


def get_artifact_download(
    db: Session, settings: Settings, artifact_id: str
) -> tuple[ExperimentArtifact, Path]:
    record = db.get(ExperimentArtifact, artifact_id)
    if record is None:
        raise AppError("artifact_not_found", f"Artifact '{artifact_id}' was not found.", 404)
    path = resolve_artifact_path(settings, record.storage_path)
    if not path.exists():
        raise AppError("artifact_file_missing", "Artifact file is missing on disk.", 404)
    return record, path


def delete_artifact(db: Session, settings: Settings, artifact_id: str) -> None:
    record = db.get(ExperimentArtifact, artifact_id)
    if record is None:
        raise AppError("artifact_not_found", f"Artifact '{artifact_id}' was not found.", 404)
    storage_path = record.storage_path
    db.delete(record)
    db.commit()
    delete_artifact_file(settings, storage_path)


def get_results_summary(
    db: Session, project_id: str, experiment_ids: list[str] | None = None
) -> ResultsSummaryResponse:
    get_project_or_404(db, project_id)
    exp_stmt = select(Experiment).where(Experiment.project_id == project_id)
    if experiment_ids:
        exp_stmt = exp_stmt.where(Experiment.id.in_(experiment_ids))
    exps = list(db.scalars(exp_stmt.order_by(Experiment.created_at.asc())))
    if not exps:
        return ResultsSummaryResponse(project_id=project_id, metric_names=[], points=[])

    exp_map = {e.id: e for e in exps}
    ds_ids = [e.dataset_id for e in exps if e.dataset_id]
    ds_names: dict[str, str] = {}
    if ds_ids:
        for ds in db.scalars(select(Dataset).where(Dataset.id.in_(ds_ids))):
            ds_names[ds.id] = ds.name

    runs = list(
        db.scalars(
            select(ExperimentRun)
            .where(ExperimentRun.experiment_id.in_(list(exp_map.keys())))
            .order_by(ExperimentRun.run_number.asc())
        )
    )
    if not runs:
        return ResultsSummaryResponse(project_id=project_id, metric_names=[], points=[])

    run_map = {r.id: r for r in runs}
    metrics = list(
        db.scalars(
            select(ExperimentMetric)
            .where(ExperimentMetric.run_id.in_(list(run_map.keys())))
            .order_by(ExperimentMetric.step.asc(), ExperimentMetric.recorded_at.asc())
        )
    )

    points: list[ResultsMetricSeriesPoint] = []
    metric_names: set[str] = set()
    for m in metrics:
        run = run_map[m.run_id]
        exp = exp_map[run.experiment_id]
        metric_names.add(m.metric_name)
        points.append(
            ResultsMetricSeriesPoint(
                experiment_id=exp.id,
                experiment_name=exp.name,
                dataset_id=exp.dataset_id,
                dataset_name=ds_names.get(exp.dataset_id) if exp.dataset_id else None,
                run_id=run.id,
                run_number=run.run_number,
                run_status=run.status,  # type: ignore[arg-type]
                metric_name=m.metric_name,
                metric_value=m.metric_value,
                step=m.step,
                recorded_at=m.recorded_at,
            )
        )

    return ResultsSummaryResponse(
        project_id=project_id,
        metric_names=sorted(metric_names),
        points=points,
    )


def _fetch_run_metric_values(
    db: Session, project_id: str, run_ids: list[str], metric_name: str
) -> list[ExperimentMetric]:
    if not run_ids:
        return []
    rows = list(
        db.scalars(
            select(ExperimentMetric)
            .join(ExperimentRun, ExperimentRun.id == ExperimentMetric.run_id)
            .join(Experiment, Experiment.id == ExperimentRun.experiment_id)
            .where(
                Experiment.project_id == project_id,
                ExperimentMetric.run_id.in_(run_ids),
                ExperimentMetric.metric_name == metric_name,
            )
            .order_by(ExperimentMetric.run_id.asc(), ExperimentMetric.step.asc(), ExperimentMetric.recorded_at.asc())
        )
    )
    return rows


def run_statistical_analysis(
    db: Session, project_id: str, payload: StatisticalAnalysisRequest
) -> StatisticalAnalysisResponse:
    get_project_or_404(db, project_id)
    group_a_rows = _fetch_run_metric_values(db, project_id, payload.group_a_run_ids, payload.metric_name)
    group_a = [r.metric_value for r in group_a_rows]
    if not group_a:
        raise AppError(
            "insufficient_metric_points",
            f"No recorded values for metric '{payload.metric_name}' in Group A runs.",
            400,
        )

    if payload.test_type == "descriptive":
        stats = compute_descriptive_stats(group_a)
        warnings: list[str] = []
        if len(group_a) < 3:
            warnings.append("Sample size n < 3; confidence interval and spread estimates have high uncertainty.")
        return StatisticalAnalysisResponse(
            test_type="descriptive",
            metric_name=payload.metric_name,
            sample_sizes={"group_a": len(group_a)},
            statistics=stats,
            summary=(
                f"Across n={len(group_a)} measurements of {payload.metric_name}, "
                f"mean={stats['mean']} (SD={stats['std']}, median={stats['median']})."
            ),
            assumptions=[
                "Observations within the selected runs are finite numeric metric recordings.",
                "95% confidence interval assumes approximate normality of the sample mean under Student's t.",
            ],
            warnings=warnings,
        )

    if payload.test_type == "welch_t":
        if not payload.group_b_run_ids:
            raise AppError("missing_comparison_group", "Select Group B runs to run Welch's t-test.", 400)
        group_b_rows = _fetch_run_metric_values(db, project_id, payload.group_b_run_ids, payload.metric_name)
        group_b = [r.metric_value for r in group_b_rows]
        if len(group_a) < 2 or len(group_b) < 2:
            raise AppError(
                "insufficient_sample_size",
                "Welch's t-test requires at least 2 recorded values for this metric in both Group A and Group B.",
                400,
            )
        stats, warnings = compute_welch_t_test(group_a, group_b)
        p_val = stats.get("p_value")
        sig_note = (
            f"p={p_val} ({'statistically significant at alpha=0.05' if p_val < 0.05 else 'not significant at alpha=0.05'})"
            if p_val is not None
            else "p-value undefined"
        )
        return StatisticalAnalysisResponse(
            test_type="welch_t",
            metric_name=payload.metric_name,
            sample_sizes={"group_a": len(group_a), "group_b": len(group_b)},
            statistics=stats,
            summary=(
                f"Group A (n={len(group_a)}, mean={stats['mean_a']}) vs Group B (n={len(group_b)}, mean={stats['mean_b']}): "
                f"mean diff={stats['mean_diff']}, t={stats['t_statistic']}, {sig_note}."
            ),
            assumptions=[
                "Two groups consist of independent metric observations (e.g., separate folds, seeds, or steps).",
                "Does not assume equal variances between Group A and Group B (Welch-Satterthwaite correction).",
            ],
            warnings=warnings,
        )

    # pearson_correlation
    sec_metric = (payload.secondary_metric_name or "").strip()
    if not sec_metric:
        raise AppError(
            "missing_secondary_metric",
            "Select a secondary metric to compute Pearson correlation.",
            400,
        )
    sec_rows = _fetch_run_metric_values(db, project_id, payload.group_a_run_ids, sec_metric)
    # Pair by (run_id, step) when steps exist, or sequential index within each run
    pair_a: dict[tuple[str, int], float] = {}
    seq_counters: dict[str, int] = {}
    for r in group_a_rows:
        key_step = r.step if r.step is not None else seq_counters.get(r.run_id, 0)
        if r.step is None:
            seq_counters[r.run_id] = key_step + 1
        pair_a[(r.run_id, key_step)] = r.metric_value

    xs: list[float] = []
    ys: list[float] = []
    sec_counters: dict[str, int] = {}
    for r in sec_rows:
        key_step = r.step if r.step is not None else sec_counters.get(r.run_id, 0)
        if r.step is None:
            sec_counters[r.run_id] = key_step + 1
        if (r.run_id, key_step) in pair_a:
            xs.append(pair_a[(r.run_id, key_step)])
            ys.append(r.metric_value)

    if len(xs) < 3:
        raise AppError(
            "insufficient_paired_points",
            f"At least 3 paired step observations between '{payload.metric_name}' and '{sec_metric}' are required.",
            400,
        )
    stats, warnings = compute_pearson_correlation(xs, ys)
    return StatisticalAnalysisResponse(
        test_type="pearson_correlation",
        metric_name=payload.metric_name,
        secondary_metric_name=sec_metric,
        sample_sizes={"paired": len(xs)},
        statistics=stats,
        summary=(
            f"Paired Pearson correlation (n={len(xs)}) between {payload.metric_name} and {sec_metric}: "
            f"r={stats['r']}, R^2={stats['r_squared']}, p={stats['p_value']}."
        ),
        assumptions=[
            "Evaluates linear association across step-aligned observations within the selected runs.",
            "Correlation does not imply causation.",
        ],
        warnings=warnings,
    )


def _serialize_finding(db: Session, rec: ResearchFinding) -> ResearchFindingResponse:
    exp = db.get(Experiment, rec.experiment_id)
    ds = db.get(Dataset, rec.dataset_id) if rec.dataset_id else None
    return ResearchFindingResponse(
        id=rec.id,
        project_id=rec.project_id,
        experiment_id=rec.experiment_id,
        experiment_name=exp.name if exp else rec.experiment_id,
        dataset_id=rec.dataset_id,
        dataset_name=ds.name if ds else None,
        run_ids=[str(r) for r in (rec.run_ids_json or [])],
        title=rec.title,
        summary=rec.summary,
        assumptions=rec.assumptions,
        limitations=rec.limitations,
        statistical_test=rec.statistical_test_json,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def list_findings(db: Session, project_id: str) -> list[ResearchFindingResponse]:
    get_project_or_404(db, project_id)
    rows = list(
        db.scalars(
            select(ResearchFinding)
            .where(ResearchFinding.project_id == project_id)
            .order_by(ResearchFinding.created_at.desc())
        )
    )
    return [_serialize_finding(db, r) for r in rows]


def create_finding(
    db: Session, project_id: str, payload: ResearchFindingCreate
) -> ResearchFindingResponse:
    get_project_or_404(db, project_id)
    exp = get_experiment_or_404(db, payload.experiment_id)
    if exp.project_id != project_id:
        raise AppError("experiment_project_mismatch", "Experiment does not belong to this project.", 400)

    now = utc_now()
    rec = ResearchFinding(
        project_id=project_id,
        experiment_id=exp.id,
        dataset_id=exp.dataset_id,
        run_ids_json=payload.run_ids or [],
        title=payload.title.strip(),
        summary=payload.summary.strip(),
        assumptions=(payload.assumptions or "").strip() or None,
        limitations=(payload.limitations or "").strip() or None,
        statistical_test_json=payload.statistical_test,
        created_at=now,
        updated_at=now,
    )
    db.add(rec)

    if payload.save_as_note:
        ds = db.get(Dataset, exp.dataset_id) if exp.dataset_id else None
        note_lines = [
            f"Source experiment: {exp.name} ({exp.id})",
            f"Source dataset: {ds.name if ds else 'None linked'}",
            "",
            payload.summary.strip(),
        ]
        if rec.assumptions:
            note_lines.extend(["", f"Assumptions: {rec.assumptions}"])
        if rec.limitations:
            note_lines.extend(["", f"Limitations: {rec.limitations}"])
        db.add(
            Note(
                project_id=project_id,
                title=f"Experiment Finding: {rec.title}"[:255],
                content="\n".join(note_lines),
                created_at=now,
                updated_at=now,
            )
        )

    db.commit()
    db.refresh(rec)
    return _serialize_finding(db, rec)


def delete_finding(db: Session, finding_id: str) -> None:
    rec = db.get(ResearchFinding, finding_id)
    if rec is None:
        raise AppError("finding_not_found", f"Research finding '{finding_id}' was not found.", 404)
    db.delete(rec)
    db.commit()
