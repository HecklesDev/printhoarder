from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from printhoarder.catalog import CatalogModel
from printhoarder.config import Settings
from printhoarder.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def configured(tmp_path, monkeypatch):
    data_dir = tmp_path / "app data #1"
    storage_dir = tmp_path / "model storage"
    monkeypatch.setenv("PRINTHOARDER_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PRINTHOARDER_STORAGE_DIR", str(storage_dir))
    return Settings.from_environment(), Config(str(ROOT / "backend" / "alembic.ini"))


def test_unmigrated_catalog(configured):
    settings, _ = configured
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/health")
        assert response.status_code == 503
        assert response.json() == {"status": "degraded", "version": "0.1.0"}
        assert client.get("/api/models").status_code == 503
        assert client.get("/api/version").json() == {"name": "PrintHoarder", "version": "0.1.0"}
    assert not settings.data_dir.exists()
    assert settings.storage_dir.is_dir()


def test_migration_and_empty_catalog(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    command.check(migration)
    assert (settings.data_dir / "catalog.sqlite3").is_file()
    assert settings.data_dir != settings.storage_dir
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": "0.1.0"}
        assert response.headers["Cache-Control"] == "no-store"
        assert client.get("/api/models").json() == []


def test_catalog_reads_persisted_record(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            session.add(CatalogModel(
                original_filename="synthetic.stl",
                storage_path="synthetic.stl",
                sha256="0" * 64,
                format="stl",
                size_bytes=42,
            ))
            session.commit()
    finally:
        engine.dispose()

    with TestClient(create_app(settings)) as client:
        response = client.get("/api/models")
        assert response.status_code == 200
        assert response.json() == [{
            "id": 1,
            "original_filename": "synthetic.stl",
            "format": "stl",
            "size_bytes": 42,
        }]


def test_migration_downgrade_and_upgrade(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    command.downgrade(migration, "base")
    engine = create_engine(settings.database_url)
    try:
        assert "catalog_models" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").status_code == 503
        command.upgrade(migration, "head")
        assert client.get("/api/health").status_code == 200
