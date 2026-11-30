from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.schemas.release4 import BackupRestoreResponse, BackupSnapshotResponse
from app.services.storage import sanitize_filename


def backups_root(settings: Settings) -> Path:
    root = (settings.resolved_data_dir / "backups").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _add_directory_to_zip(zf: zipfile.ZipFile, base_dir: Path, arc_prefix: str) -> bool:
    if not base_dir.exists():
        return False
    added = False
    for path in sorted(base_dir.rglob("*")):
        if path.is_file():
            rel = path.relative_to(base_dir)
            zf.write(path, arcname=f"{arc_prefix}/{rel.as_posix()}")
            added = True
    return added


def _resolve_sqlite_db_path(settings: Settings) -> Path:
    url = make_url(settings.resolved_database_url)
    if url.drivername.startswith("sqlite") and url.database and url.database != ":memory:":
        return Path(url.database).expanduser().resolve()
    return (settings.resolved_data_dir / "database" / "researchpilot.db").resolve()


def create_backup_snapshot(
    settings: Settings, *, filename_prefix: str = "researchpilot_backup_"
) -> BackupSnapshotResponse:
    """Create a zip backup of the SQLite database and managed research files (excluding secrets)."""
    root = backups_root(settings)
    now = utc_now()
    stamp = now.strftime("%Y%m%d_%H%M%SZ")
    filename = f"{filename_prefix}{stamp}.zip"
    target = (root / filename).resolve()
    if target.exists():
        micro_stamp = now.strftime("%Y%m%d_%H%M%S_%fZ")
        filename = f"{filename_prefix}{micro_stamp}.zip"
        target = (root / filename).resolve()
    if not target.is_relative_to(root):
        raise AppError("invalid_backup_path", "Invalid backup path.", 400)

    includes: list[str] = []
    db_path = _resolve_sqlite_db_path(settings)
    manifest = {
        "created_at": now.isoformat(),
        "app_name": settings.app_name,
        "environment": settings.environment,
        "notes": "Secrets and .env credentials are intentionally excluded.",
    }

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
        if db_path.exists():
            with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                src = sqlite3.connect(str(db_path))
                dst = sqlite3.connect(str(tmp_path))
                try:
                    src.backup(dst)
                finally:
                    dst.close()
                    src.close()
                zf.write(tmp_path, arcname="database/researchpilot.db")
                includes.append("database/researchpilot.db")
            finally:
                tmp_path.unlink(missing_ok=True)

        for folder in ("documents", "datasets", "artifacts", "exports"):
            if _add_directory_to_zip(zf, settings.resolved_data_dir / folder, folder):
                includes.append(folder)

    return BackupSnapshotResponse(
        filename=filename,
        size_bytes=target.stat().st_size,
        created_at=now,
        includes=includes,
    )


def list_backups(settings: Settings) -> list[BackupSnapshotResponse]:
    root = backups_root(settings)
    items: list[BackupSnapshotResponse] = []
    for path in sorted(root.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        includes: list[str] = []
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                if "database/researchpilot.db" in names:
                    includes.append("database/researchpilot.db")
                for folder in ("documents", "datasets", "artifacts", "exports"):
                    if any(n.startswith(f"{folder}/") for n in names):
                        includes.append(folder)
        except zipfile.BadZipFile:
            continue
        items.append(
            BackupSnapshotResponse(
                filename=path.name,
                size_bytes=stat.st_size,
                created_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                includes=includes,
            )
        )
    return items


def resolve_backup_file(settings: Settings, filename: str) -> Path:
    safe_name = sanitize_filename(filename, fallback="backup.zip")
    root = backups_root(settings)
    target = (root / safe_name).resolve()
    if not target.is_relative_to(root) or not target.exists():
        raise AppError("backup_not_found", f"Backup '{filename}' was not found.", 404)
    return target


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    for member in zf.infolist():
        if member.is_dir():
            continue
        target = (dest_resolved / member.filename).resolve()
        if not target.is_relative_to(dest_resolved):
            raise AppError(
                "invalid_backup_archive",
                f"Backup archive contains unsafe path '{member.filename}'.",
                400,
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(member, "r") as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)


def restore_backup_snapshot(
    settings: Settings,
    filename: str,
    *,
    create_safety_backup: bool = True,
) -> BackupRestoreResponse:
    """Validate and restore a portable ZIP backup archive with pre-restore safety snapshot."""
    archive_path = resolve_backup_file(settings, filename)
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            names = set(zf.namelist())
            if "database/researchpilot.db" not in names:
                raise AppError(
                    "invalid_backup_archive",
                    "Backup archive does not contain 'database/researchpilot.db'.",
                    400,
                )
    except zipfile.BadZipFile as exc:
        raise AppError("invalid_backup_archive", f"Corrupt backup zip: {exc}", 400) from exc

    pre_backup_name: str | None = None
    live_db = _resolve_sqlite_db_path(settings)
    if create_safety_backup and live_db.exists():
        safety = create_backup_snapshot(settings, filename_prefix="pre_restore_")
        pre_backup_name = safety.filename

    restored_folders: list[str] = []
    with tempfile.TemporaryDirectory() as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        with zipfile.ZipFile(archive_path, "r") as zf:
            _safe_extract_zip(zf, tmp_dir)

        extracted_db = tmp_dir / "database" / "researchpilot.db"
        # Verify restored SQLite integrity & core tables before overwriting live DB
        try:
            check_conn = sqlite3.connect(str(extracted_db))
            try:
                integrity = check_conn.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise AppError("invalid_backup_database", "Backup SQLite failed integrity_check.", 400)
                verified_projects = int(check_conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0])
                verified_documents = int(check_conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
            finally:
                check_conn.close()
        except sqlite3.DatabaseError as exc:
            raise AppError(
                "invalid_backup_database",
                f"Backup SQLite file is invalid or incompatible: {exc}",
                400,
            ) from exc

        live_db.parent.mkdir(parents=True, exist_ok=True)
        src_conn = sqlite3.connect(str(extracted_db))
        dst_conn = sqlite3.connect(str(live_db))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        restored_folders.append("database/researchpilot.db")

        for folder in ("documents", "datasets", "artifacts", "exports"):
            src_folder = tmp_dir / folder
            dst_folder = settings.resolved_data_dir / folder
            if dst_folder.exists():
                shutil.rmtree(dst_folder, ignore_errors=True)
            if src_folder.exists():
                shutil.copytree(src_folder, dst_folder)
                restored_folders.append(folder)
            else:
                dst_folder.mkdir(parents=True, exist_ok=True)

    return BackupRestoreResponse(
        restored_from=archive_path.name,
        pre_restore_backup=pre_backup_name,
        restored_folders=restored_folders,
        verified_projects=verified_projects,
        verified_documents=verified_documents,
    )
