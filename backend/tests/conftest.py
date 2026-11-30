from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app


def run_alembic_upgrade(database_url: str) -> None:
    backend_dir = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", database_url)
    command.upgrade(alembic_cfg, "head")


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    db_path = data_dir / "database" / "test.db"
    db_url = f"sqlite:///{db_path}"
    settings = Settings(
        environment="test",
        data_dir=data_dir,
        database_url=db_url,
    )
    settings.ensure_data_directories()
    run_alembic_upgrade(db_url)
    return settings


@pytest.fixture()
def client(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client
