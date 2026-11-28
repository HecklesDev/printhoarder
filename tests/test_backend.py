from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack
from urllib.parse import quote

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from printhoarder.catalog import CatalogModel
from printhoarder.config import Settings
from printhoarder.main import create_app

ROOT = Path(__file__).resolve().parents[1]
ASCII_STL = b"""solid triangle
  facet normal 0 0 1
    outer loop
      vertex 0 0 0
      vertex 1 0 0
      vertex 0 1 0
    endloop
  endfacet
endsolid triangle
"""
BINARY_STL = b"solid binary header".ljust(80, b"\0") + pack(
    "<I12fH", 1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0x8000
)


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
    command.upgrade(migration, "0001_catalog")
    engine = create_engine(settings.database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO catalog_models "
                "(original_filename, storage_path, sha256, format, size_bytes, created_at) "
                "VALUES ('synthetic.stl', 'synthetic.stl', :sha256, 'stl', 42, CURRENT_TIMESTAMP)"
            ), {"sha256": "0" * 64})
    finally:
        engine.dispose()
    command.upgrade(migration, "head")

    with TestClient(create_app(settings)) as client:
        response = client.get("/api/models")
        assert response.status_code == 200
        assert response.json() == [{
            "id": 1,
            "original_filename": "synthetic.stl",
            "current_filename": "synthetic.stl",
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


def upload(client, filename, data=ASCII_STL):
    return client.post("/api/models", content=data, headers={
        "content-type": "application/octet-stream",
        "x-filename": quote(filename, safe=""),
    })


@pytest.mark.parametrize("data", [ASCII_STL, BINARY_STL], ids=["ascii", "binary"])
def test_import_rename_search_survives_app_restart(configured, data):
    settings, migration = configured
    command.upgrade(migration, "head")
    original_filename = "Pièce 100%.STL"
    current_filename = "Équerre.stl"

    with TestClient(create_app(settings)) as client:
        response = upload(client, original_filename, data)
        assert response.status_code == 201
        imported = response.json()
        assert imported["current_filename"] == original_filename
        assert imported["size_bytes"] == len(data)
        assert client.get("/api/models").json() == [imported]

        response = client.patch(f"/api/models/{imported['id']}", json={"filename": current_filename})
        assert response.status_code == 200
        renamed = response.json()
        assert renamed == {**imported, "current_filename": current_filename}

    with TestClient(create_app(settings)) as restarted:
        for query in ["100%", "E\u0301QUERRE", "piÈce"]:
            assert restarted.get("/api/models", params={"q": query}).json() == [renamed]
        assert restarted.get("/api/models", params={"q": "_"}).json() == []
        preview = restarted.get(f"/api/models/{imported['id']}/preview")
        assert preview.status_code == 200
        assert preview.headers["content-type"] == "model/stl"
        assert preview.headers["cache-control"] == "no-store"
        assert preview.content == data

    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            model = session.scalars(select(CatalogModel)).one()
            assert model.sha256 == sha256(data).hexdigest()
            stored = settings.storage_dir / model.storage_path
            assert stored.read_bytes() == data
            assert set(settings.storage_dir.rglob("*.stl")) == {stored}
    finally:
        engine.dispose()


def test_model_images_reject_modified_missing_and_outside_files(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    engine = create_engine(settings.database_url)
    try:
        with TestClient(create_app(settings)) as client:
            imported = upload(client, "preview.stl").json()
            model_url = f"/api/models/{imported['id']}"
            urls = [f"{model_url}/{route}" for route in ("preview", "thumbnail")]
            assert client.get(f"{model_url}/thumbnail").status_code == 200
            assert client.get("/api/models/999/preview").status_code == 404
            assert client.get("/api/models/999/thumbnail").status_code == 404

            with Session(engine) as session:
                model = session.get(CatalogModel, imported["id"])
                original = settings.storage_dir / model.storage_path
                original.write_bytes(ASCII_STL.replace(b"triangle", b"TRIANGLE"))
                assert [client.get(url).status_code for url in urls] == [422, 422]
                original.unlink()
                assert [client.get(url).status_code for url in urls] == [404, 404]

                outside = settings.storage_dir.parent / "outside.stl"
                outside.write_bytes(ASCII_STL)
                model.storage_path = "../outside.stl"
                session.commit()
            assert [client.get(url).status_code for url in urls] == [404, 404]
    finally:
        engine.dispose()


@pytest.mark.parametrize("data", [ASCII_STL, BINARY_STL], ids=["ascii", "binary"])
def test_thumbnail_is_generated_and_reused_after_rename_and_restart(configured, monkeypatch, data):
    settings, migration = configured
    command.upgrade(migration, "head")
    cache = settings.data_dir / "thumbnails"
    digest = sha256(data).hexdigest()
    with TestClient(create_app(settings)) as client:
        response = upload(client, "thumbnail.stl", data)
        assert response.status_code == 201
        model_url = f"/api/models/{response.json()['id']}"
        assert not cache.exists()
        image = client.get(f"{model_url}/thumbnail")
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/png"
        assert image.headers["cache-control"] == "no-store"
        with Image.open(BytesIO(image.content)) as thumbnail:
            assert thumbnail.size == (192, 144)
            assert thumbnail.getchannel("A").getbbox() is not None
        files = list(cache.rglob("*.png"))
        assert len(files) == 1 and files[0].stem == digest
        assert files[0].read_bytes() == image.content
        renamed = client.patch(model_url, json={"filename": "renamed.stl"})
        assert renamed.status_code == 200

    def unexpected_render(_):
        pytest.fail("An existing thumbnail should be reused.")

    monkeypatch.setattr("printhoarder.thumbnails.render_thumbnail", unexpected_render)
    with TestClient(create_app(settings)) as restarted:
        assert restarted.get(f"{model_url}/thumbnail").content == image.content
        assert restarted.get(f"{model_url}/preview").content == data


def test_thumbnail_unavailable_keeps_catalog_usable(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    degenerate = ASCII_STL.replace(b"vertex 1 0 0", b"vertex 0 0 0")
    with TestClient(create_app(settings)) as client:
        response = upload(client, "degenerate.stl", degenerate)
        assert response.status_code == 201
        model_url = f"/api/models/{response.json()['id']}"
        assert client.get(f"{model_url}/thumbnail").status_code == 422
        assert client.patch(model_url, json={"filename": "renamed.stl"}).status_code == 200
        assert client.get("/api/models", params={"q": "renamed"}).json()[0]["current_filename"] == "renamed.stl"


def test_thumbnail_is_served_when_cache_is_unwritable(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    (settings.data_dir / "thumbnails").write_text("not a directory", encoding="utf-8")
    with TestClient(create_app(settings)) as client:
        response = upload(client, "uncached.stl")
        assert response.status_code == 201
        image = client.get(f"/api/models/{response.json()['id']}/thumbnail")
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/png"


def test_concurrent_imports_and_rename_collisions(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client, ThreadPoolExecutor(max_workers=2) as workers:
        uploads = [
            ("Triangle.stl", ASCII_STL),
            ("TRIANGLE.STL", ASCII_STL.replace(b"vertex 1 0 0", b"vertex 2 0 0")),
        ]
        imported, conflict = sorted(
            workers.map(lambda item: upload(client, *item), uploads),
            key=lambda result: result.status_code,
        )
        assert (imported.status_code, conflict.status_code) == (201, 409)
        assert conflict.json() == {"detail": "A model with that filename already exists."}
        # The binary form has the same triangle geometry but different bytes.
        other = upload(client, "Other.stl", BINARY_STL).json()
        response = client.patch(f"/api/models/{other['id']}", json={"filename": "triangle.stl"})
        assert response.status_code == 409
        assert client.get("/api/models").json()[0] == other
        assert len(list(settings.storage_dir.iterdir())) == 2


@pytest.mark.parametrize("data", [ASCII_STL, BINARY_STL], ids=["ascii", "binary"])
def test_exact_duplicates_report_the_existing_record_after_rename_and_restart(configured, data):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        first = upload(client, "First.stl", data)
        assert first.status_code == 201
        model_url = f"/api/models/{first.json()['id']}"
        duplicate = upload(client, "First.stl", data)
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "duplicate_stl"
        renamed = client.patch(model_url, json={"filename": "Équerre.stl"})
        assert renamed.status_code == 200

    with TestClient(create_app(settings)) as restarted:
        duplicate = upload(restarted, "Different name.stl", data)
        assert duplicate.status_code == 409
        assert duplicate.json() == {"detail": {
            "code": "duplicate_stl",
            "message": "This STL is already in your library.",
            "existing": renamed.json(),
        }}
        assert restarted.get("/api/models").json() == [renamed.json()]
        assert restarted.get(f"{model_url}/preview").content == data
    stored, = settings.storage_dir.glob("*/original.stl")
    assert stored.read_bytes() == data
    assert list(settings.storage_dir.iterdir()) == [stored.parent]


def test_concurrent_duplicate_uploads_save_one_copy(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client, ThreadPoolExecutor(max_workers=2) as workers:
        imported, duplicate = sorted(
            workers.map(lambda name: upload(client, name), ["First.stl", "Copy.stl"]),
            key=lambda result: result.status_code,
        )
        assert (imported.status_code, duplicate.status_code) == (201, 409)
        assert duplicate.json()["detail"]["existing"] == imported.json()
        assert client.get("/api/models").json() == [imported.json()]
    assert len(list(settings.storage_dir.iterdir())) == 1


def test_duplicate_check_preserves_preexisting_matching_records(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        first = upload(client, "First.stl").json()
        legacy = settings.storage_dir / "legacy-copy.stl"
        legacy.write_bytes(ASCII_STL)
        engine = create_engine(settings.database_url)
        try:
            with Session(engine) as session, session.begin():
                session.add(CatalogModel(
                    original_filename=legacy.name,
                    storage_path=legacy.name,
                    sha256=sha256(ASCII_STL).hexdigest(),
                    format="stl",
                    size_bytes=len(ASCII_STL),
                ))
        finally:
            engine.dispose()
        before = client.get("/api/models").json()
        duplicate = upload(client, "Another.stl")
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["existing"] == first
        assert client.get("/api/models").json() == before
        assert legacy.read_bytes() == ASCII_STL
        assert len(list(settings.storage_dir.iterdir())) == 2


def test_invalid_uploads_leave_no_files(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        for name in ("../escape.stl", "nested\\escape.stl", "CON.details.stl", "wrong.obj"):
            assert upload(client, name).status_code == 422
        assert upload(client, "truncated.stl", BINARY_STL[:-1]).status_code == 422
        assert upload(client, "invalid.stl", b"solid invalid\nendsolid invalid").status_code == 422
        assert upload(client, "large.stl", b"0" * (10 * 1024 * 1024 + 1)).status_code == 413
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []


def test_failed_storage_write_rolls_back(configured, monkeypatch):
    settings, migration = configured
    command.upgrade(migration, "head")

    def fail_sync(_):
        raise OSError("simulated failed storage sync")

    with TestClient(create_app(settings)) as client:
        with monkeypatch.context() as patch:
            patch.setattr("printhoarder.library.fsync", fail_sync)
            assert upload(client, "Retry.stl").status_code == 503
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []
        assert upload(client, "Retry.stl").status_code == 201
