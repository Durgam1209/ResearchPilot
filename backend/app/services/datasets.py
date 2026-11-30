import csv
from dataclasses import dataclass, field
import io
import json
import math
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import new_uuid, utc_now
from app.models.research_studio import Dataset, Experiment, ExperimentRun
from app.schemas.release3 import (
    DatasetAssociatedExperiment,
    DatasetColumnProfile,
    DatasetFormat,
    DatasetResponse,
    DatasetRowsResponse,
    DatasetUpdate,
)
from app.services.projects import get_project_or_404
from app.services.statistics import compute_descriptive_stats
from app.services.storage import (
    delete_dataset_file,
    resolve_dataset_path,
    write_dataset_bytes,
)

_MAX_UNIQUE_TRACK = 1000
_MAX_SAMPLE_VALUES = 5
_MAX_EXACT_MEDIAN_VALUES = 50_000


@dataclass
class _ColumnAccumulator:
    name: str
    non_null_count: int = 0
    missing_count: int = 0
    numeric_count: int = 0
    boolean_count: int = 0
    sum_val: float = 0.0
    m2_val: float = 0.0
    min_val: float | None = None
    max_val: float | None = None
    numeric_reservoir: list[float] = field(default_factory=list)
    unique_values: set[str] = field(default_factory=set)
    samples: list[str] = field(default_factory=list)

    def observe(self, raw_val: Any) -> None:
        if raw_val is None:
            self.missing_count += 1
            return
        text = str(raw_val).strip()
        if text == "" or text.lower() in {"na", "n/a", "nan", "null", "none"}:
            self.missing_count += 1
            return

        self.non_null_count += 1
        if len(self.unique_values) < _MAX_UNIQUE_TRACK:
            self.unique_values.add(text)
        if len(self.samples) < _MAX_SAMPLE_VALUES and text not in self.samples:
            self.samples.append(text[:80])

        low = text.lower()
        if low in {"true", "false"}:
            self.boolean_count += 1
            return

        try:
            num = float(text)
            if math.isfinite(num):
                self.numeric_count += 1
                delta = num - self.sum_val
                self.sum_val += delta / self.numeric_count
                delta2 = num - self.sum_val
                self.m2_val += delta * delta2
                self.min_val = num if self.min_val is None else min(self.min_val, num)
                self.max_val = num if self.max_val is None else max(self.max_val, num)
                if len(self.numeric_reservoir) < _MAX_EXACT_MEDIAN_VALUES:
                    self.numeric_reservoir.append(num)
        except ValueError:
            pass

    def finalize(self) -> dict[str, Any]:
        if self.non_null_count == 0:
            inferred = "empty"
        elif self.numeric_count == self.non_null_count:
            inferred = "numeric"
        elif self.boolean_count == self.non_null_count:
            inferred = "boolean"
        else:
            inferred = "text"

        mean_out = None
        std_out = None
        min_out = None
        median_out = None
        max_out = None
        if inferred == "numeric" and self.numeric_count > 0:
            mean_out = round(self.sum_val, 6)
            std_out = (
                round(math.sqrt(self.m2_val / (self.numeric_count - 1)), 6)
                if self.numeric_count >= 2
                else 0.0
            )
            min_out = round(self.min_val, 6) if self.min_val is not None else None
            max_out = round(self.max_val, 6) if self.max_val is not None else None
            if self.numeric_reservoir:
                desc = compute_descriptive_stats(self.numeric_reservoir)
                median_out = desc["median"]

        return {
            "name": self.name,
            "inferred_type": inferred,
            "non_null_count": self.non_null_count,
            "missing_count": self.missing_count,
            "unique_count": len(self.unique_values),
            "mean": mean_out,
            "std": std_out,
            "min": min_out,
            "median": median_out,
            "max": max_out,
            "sample_values": self.samples,
        }


def _detect_format(filename: str) -> DatasetFormat:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        return "csv"
    if suffix == ".tsv":
        return "tsv"
    if suffix == ".json":
        return "json"
    raise AppError(
        "unsupported_dataset_format",
        "Only CSV (.csv), TSV (.tsv), and JSON array (.json) dataset files are supported.",
        400,
    )


def _profile_delimited(text: str, delimiter: str) -> tuple[int, list[dict[str, Any]]]:
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise AppError("empty_dataset", "Uploaded dataset file has no header row.", 400) from exc

    headers = [h.strip() or f"column_{idx + 1}" for idx, h in enumerate(raw_headers)]
    accumulators = [_ColumnAccumulator(name=h) for h in headers]
    row_count = 0

    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        row_count += 1
        for idx, acc in enumerate(accumulators):
            acc.observe(row[idx] if idx < len(row) else None)

    return row_count, [acc.finalize() for acc in accumulators]


def _profile_json_records(text: str) -> tuple[int, list[dict[str, Any]]]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AppError("invalid_dataset_json", f"Invalid JSON dataset: {exc}", 400) from exc

    if not isinstance(parsed, list) or not all(isinstance(r, dict) for r in parsed):
        raise AppError(
            "invalid_dataset_json",
            "JSON dataset must be an array of JSON objects.",
            400,
        )
    if not parsed:
        raise AppError("empty_dataset", "JSON dataset contains zero records.", 400)

    headers: list[str] = list(dict.fromkeys(str(k) for rec in parsed for k in rec.keys()))
    accumulators = {h: _ColumnAccumulator(name=h) for h in headers}
    for rec in parsed:
        for h in headers:
            accumulators[h].observe(rec.get(h))

    return len(parsed), [accumulators[h].finalize() for h in headers]


def _serialize_dataset(db: Session, record: Dataset) -> DatasetResponse:
    experiments = list(
        db.scalars(
            select(Experiment)
            .where(Experiment.dataset_id == record.id)
            .order_by(Experiment.updated_at.desc())
        )
    )
    run_counts: dict[str, int] = {}
    if experiments:
        exp_ids = [e.id for e in experiments]
        rows = db.execute(
            select(ExperimentRun.experiment_id, func.count(ExperimentRun.id))
            .where(ExperimentRun.experiment_id.in_(exp_ids))
            .group_by(ExperimentRun.experiment_id)
        ).all()
        run_counts = {str(eid): int(cnt) for eid, cnt in rows}

    return DatasetResponse(
        id=record.id,
        project_id=record.project_id,
        name=record.name,
        description=record.description,
        original_filename=record.original_filename,
        file_format=record.file_format,  # type: ignore[arg-type]
        file_size=record.file_size,
        row_count=record.row_count,
        column_count=record.column_count,
        source_url=record.source_url,
        license=record.license,
        schema_columns=[
            DatasetColumnProfile.model_validate(col) for col in (record.schema_json or [])
        ],
        associated_experiments=[
            DatasetAssociatedExperiment(
                id=exp.id,
                name=exp.name,
                status=exp.status,  # type: ignore[arg-type]
                run_count=run_counts.get(exp.id, 0),
            )
            for exp in experiments
        ],
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def get_dataset_or_404(db: Session, dataset_id: str) -> Dataset:
    record = db.get(Dataset, dataset_id)
    if record is None:
        raise AppError("dataset_not_found", f"Dataset '{dataset_id}' was not found.", 404)
    return record


def upload_dataset(
    db: Session,
    settings: Settings,
    project_id: str,
    *,
    filename: str,
    content: bytes,
    name: str | None = None,
    description: str | None = None,
    source_url: str | None = None,
    license_name: str | None = None,
) -> DatasetResponse:
    get_project_or_404(db, project_id)
    if not content:
        raise AppError("empty_upload", "Uploaded dataset file cannot be empty.", 400)
    if len(content) > settings.max_upload_bytes:
        raise AppError(
            "file_too_large",
            f"Dataset exceeds maximum upload limit ({settings.max_upload_bytes} bytes).",
            413,
        )

    fmt = _detect_format(filename)
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        decoded = content.decode("latin-1")

    if fmt in ("csv", "tsv"):
        row_count, schema_cols = _profile_delimited(decoded, "\t" if fmt == "tsv" else ",")
    else:
        row_count, schema_cols = _profile_json_records(decoded)

    dataset_id = new_uuid()
    storage_path = write_dataset_bytes(settings, dataset_id, filename, content)
    display_name = (name or "").strip() or Path(filename).stem or filename
    now = utc_now()

    record = Dataset(
        id=dataset_id,
        project_id=project_id,
        name=display_name[:255],
        description=(description or "").strip() or None,
        storage_path=storage_path,
        original_filename=Path(filename).name[:255],
        file_format=fmt,
        file_size=len(content),
        row_count=row_count,
        column_count=len(schema_cols),
        source_url=(source_url or "").strip() or None,
        license=(license_name or "").strip() or None,
        schema_json=schema_cols,
        created_at=now,
        updated_at=now,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return _serialize_dataset(db, record)


def list_datasets(db: Session, project_id: str) -> list[DatasetResponse]:
    get_project_or_404(db, project_id)
    rows = list(
        db.scalars(
            select(Dataset)
            .where(Dataset.project_id == project_id)
            .order_by(Dataset.updated_at.desc())
        )
    )
    return [_serialize_dataset(db, r) for r in rows]


def get_dataset_detail(db: Session, dataset_id: str) -> DatasetResponse:
    return _serialize_dataset(db, get_dataset_or_404(db, dataset_id))


def update_dataset(db: Session, dataset_id: str, payload: DatasetUpdate) -> DatasetResponse:
    record = get_dataset_or_404(db, dataset_id)
    updates = payload.model_dump(exclude_unset=True)
    for field_name, val in updates.items():
        if isinstance(val, str):
            val = val.strip() or None
            if field_name == "name" and not val:
                raise AppError("invalid_name", "Dataset name cannot be empty.", 400)
        setattr(record, field_name, val)
    if updates:
        record.updated_at = utc_now()
        db.commit()
        db.refresh(record)
    return _serialize_dataset(db, record)


def get_dataset_rows(
    db: Session,
    settings: Settings,
    dataset_id: str,
    *,
    offset: int = 0,
    limit: int = 25,
) -> DatasetRowsResponse:
    record = get_dataset_or_404(db, dataset_id)
    file_path = resolve_dataset_path(settings, record.storage_path)
    if not file_path.exists():
        raise AppError("dataset_file_missing", "Dataset file is missing on disk.", 404)

    columns = [str(col.get("name", "")) for col in (record.schema_json or [])]
    rows_out: list[dict[str, str | None]] = []

    if record.file_format in ("csv", "tsv"):
        delimiter = "\t" if record.file_format == "tsv" else ","
        with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            raw_headers = next(reader, [])
            headers = [h.strip() or f"column_{idx + 1}" for idx, h in enumerate(raw_headers)]
            if headers:
                columns = headers
            seen = 0
            for raw_row in reader:
                if not any(cell.strip() for cell in raw_row):
                    continue
                if seen < offset:
                    seen += 1
                    continue
                if len(rows_out) >= limit:
                    break
                row_dict = {
                    col: (raw_row[idx] if idx < len(raw_row) and raw_row[idx] != "" else None)
                    for idx, col in enumerate(columns)
                }
                rows_out.append(row_dict)
                seen += 1
    else:
        parsed = json.loads(file_path.read_text(encoding="utf-8-sig", errors="replace"))
        slice_items = parsed[offset : offset + limit]
        for rec in slice_items:
            rows_out.append(
                {col: (None if rec.get(col) is None else str(rec.get(col))) for col in columns}
            )

    return DatasetRowsResponse(
        dataset_id=record.id,
        columns=columns,
        rows=rows_out,
        offset=offset,
        limit=limit,
        total_rows=record.row_count,
    )


def delete_dataset(db: Session, settings: Settings, dataset_id: str) -> None:
    record = get_dataset_or_404(db, dataset_id)
    storage_path = record.storage_path
    db.delete(record)
    db.commit()
    delete_dataset_file(settings, storage_path)
