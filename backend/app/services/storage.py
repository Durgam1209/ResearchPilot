from pathlib import Path
import re
import shutil

from app.core.config import Settings
from app.core.errors import AppError

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(name: str, fallback: str = "file") -> str:
    base = Path(name).name.strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:120] or fallback


def _storage_root(settings: Settings, folder: str) -> Path:
    root = (settings.resolved_data_dir / folder).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_resolve_under(root: Path, storage_path: str) -> Path:
    candidate = (root / storage_path).resolve()
    if not candidate.is_relative_to(root):
        raise AppError("invalid_storage_path", "Resolved storage path escapes storage root.", 400)
    return candidate


def _write_under(settings: Settings, folder: str, rel_path: str, content: bytes) -> str:
    root = _storage_root(settings, folder)
    target = _safe_resolve_under(root, rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return rel_path


def _delete_under(settings: Settings, folder: str, storage_path: str) -> None:
    root = _storage_root(settings, folder)
    target = _safe_resolve_under(root, storage_path)
    target.unlink(missing_ok=True)
    parent_dir = target.parent
    if parent_dir != root and parent_dir.is_relative_to(root):
        shutil.rmtree(parent_dir, ignore_errors=True)


def documents_root(settings: Settings) -> Path:
    return _storage_root(settings, "documents")


def build_document_storage_path(document_id: str) -> str:
    return f"{document_id}/original.pdf"


def resolve_document_path(settings: Settings, storage_path: str) -> Path:
    return _safe_resolve_under(documents_root(settings), storage_path)


def write_document_bytes(settings: Settings, document_id: str, content: bytes) -> str:
    return _write_under(settings, "documents", build_document_storage_path(document_id), content)


def delete_document_file(settings: Settings, storage_path: str) -> None:
    _delete_under(settings, "documents", storage_path)


def datasets_root(settings: Settings) -> Path:
    return _storage_root(settings, "datasets")


def resolve_dataset_path(settings: Settings, storage_path: str) -> Path:
    return _safe_resolve_under(datasets_root(settings), storage_path)


def write_dataset_bytes(
    settings: Settings, dataset_id: str, filename: str, content: bytes
) -> str:
    safe_name = sanitize_filename(filename, fallback="dataset.csv")
    return _write_under(settings, "datasets", f"{dataset_id}/{safe_name}", content)


def delete_dataset_file(settings: Settings, storage_path: str) -> None:
    _delete_under(settings, "datasets", storage_path)


def artifacts_root(settings: Settings) -> Path:
    return _storage_root(settings, "artifacts")


def resolve_artifact_path(settings: Settings, storage_path: str) -> Path:
    return _safe_resolve_under(artifacts_root(settings), storage_path)


def write_artifact_bytes(
    settings: Settings, run_id: str, artifact_id: str, filename: str, content: bytes
) -> str:
    safe_name = sanitize_filename(filename, fallback="artifact.bin")
    return _write_under(settings, "artifacts", f"{run_id}/{artifact_id}_{safe_name}", content)


def delete_artifact_file(settings: Settings, storage_path: str) -> None:
    root = artifacts_root(settings)
    target = _safe_resolve_under(root, storage_path)
    target.unlink(missing_ok=True)
    run_dir = target.parent
    if run_dir != root and run_dir.is_relative_to(root) and not any(run_dir.iterdir()):
        run_dir.rmdir()


def delete_run_artifacts_dir(settings: Settings, run_id: str) -> None:
    root = artifacts_root(settings)
    run_dir = _safe_resolve_under(root, run_id)
    if run_dir != root and run_dir.is_relative_to(root):
        shutil.rmtree(run_dir, ignore_errors=True)
