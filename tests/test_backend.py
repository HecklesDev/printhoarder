from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack, unpack_from
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect, Request

from printhoarder import backup_web, purge
from printhoarder.backup import create_backup, restore_backup, verify_backup
from printhoarder.catalog import CatalogModel
from printhoarder.config import DEFAULT_UPLOAD_MIB, MIB, Settings
from printhoarder.main import create_app
from printhoarder.three_mf import CORE, MODEL_RELATIONSHIP, PRODUCTION, RELATIONSHIPS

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
OBJ_TRIANGLE = b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"
MESH_OBJECT = """<object id="1" type="model"><mesh>
  <vertices>
    <vertex x="0" y="0" z="0"/><vertex x="2" y="0" z="0"/>
    <vertex x="0" y="3" z="0"/><vertex x="0" y="0" z="1"/>
  </vertices>
  <triangles>
    <triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/>
    <triangle v1="0" v2="3" v3="2"/><triangle v1="1" v2="2" v3="3"/>
  </triangles>
</mesh></object>"""
SLICER_SETTINGS = b'{"layer_height":"0.20","sparse_infill_density":"15%"}'


def three_mf_model(objects=MESH_OBJECT, build='<item objectid="1"/>', *, unit="millimeter", production=False):
    extension = f' xmlns:p="{PRODUCTION}" requiredextensions="p"' if production else ""
    return (
        f'<model xmlns="{CORE[1:-1]}" unit="{unit}"{extension}>'
        f"<resources>{objects}</resources><build>{build}</build></model>"
    )


def three_mf_package(model, extra=None, *, root="/3D/3dmodel.model", mode="Internal"):
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="config" ContentType="application/json"/></Types>'
        ))
        archive.writestr("_rels/.rels", (
            f'<Relationships xmlns="{RELATIONSHIPS[1:-1]}"><Relationship Id="rel0" '
            f'Type="{MODEL_RELATIONSHIP}" Target="{root}" TargetMode="{mode}"/></Relationships>'
        ))
        archive.writestr("3D/3dmodel.model", model)
        archive.writestr("Metadata/project_settings.config", SLICER_SETTINGS)
        for name, contents in (extra or {}).items():
            archive.writestr(name, contents)
    return data.getvalue()


@pytest.fixture
def configured(tmp_path, monkeypatch):
    data_dir = tmp_path / "app data #1"
    storage_dir = tmp_path / "model storage"
    monkeypatch.setenv("PRINTHOARDER_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PRINTHOARDER_STORAGE_DIR", str(storage_dir))
    monkeypatch.delenv("PRINTHOARDER_MAX_UPLOAD_MIB", raising=False)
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
                "VALUES ('synthetic.stl', 'synthetic.stl', :sha256, 'stl', 42, '2026-01-02 03:04:05')"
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
            "imported_at": "2026-01-02T03:04:05Z",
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


def test_model_media_and_details_reject_modified_missing_and_outside_files(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    engine = create_engine(settings.database_url)
    try:
        with TestClient(create_app(settings)) as client:
            imported = upload(client, "preview.stl").json()
            model_url = f"/api/models/{imported['id']}"
            urls = [f"{model_url}/{route}" for route in ("preview", "thumbnail", "details", "download")]
            assert client.get(f"{model_url}/thumbnail").status_code == 200
            assert client.get("/api/models/999/preview").status_code == 404
            assert client.get("/api/models/999/thumbnail").status_code == 404
            assert client.get("/api/models/999/details").status_code == 404

            with Session(engine) as session:
                model = session.get(CatalogModel, imported["id"])
                original = settings.storage_dir / model.storage_path
                original.write_bytes(ASCII_STL.replace(b"triangle", b"TRIANGLE"))
                assert all(client.get(url).status_code == 422 for url in urls)
                original.unlink()
                assert all(client.get(url).status_code == 404 for url in urls)

                outside = settings.storage_dir.parent / "outside.stl"
                outside.write_bytes(ASCII_STL)
                model.storage_path = "../outside.stl"
                session.commit()
            assert all(client.get(url).status_code == 404 for url in urls)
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

    def unexpected_render(*_):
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
        for name in ("../escape.stl", "nested\\escape.stl", "CON.details.stl", "wrong.ply"):
            assert upload(client, name).status_code == 422
        assert upload(client, "truncated.stl", BINARY_STL[:-1]).status_code == 422
        assert upload(client, "invalid.stl", b"solid invalid\nendsolid invalid").status_code == 422
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []


@pytest.mark.parametrize("prefix", [b"", ASCII_STL[:31], ASCII_STL, b"unrelated"])
def test_retry_checks_uncataloged_bytes(configured, prefix):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        directory = settings.storage_dir / f"model-{sha256(ASCII_STL).hexdigest()}_0"
        directory.mkdir()
        original = directory / "original.stl"
        original.write_bytes(prefix)
        response = upload(client, "Retry.stl", ASCII_STL)
        if prefix == b"unrelated":
            assert response.status_code == 503
            assert original.read_bytes() == prefix
            assert client.get("/api/models").json() == []
        else:
            assert response.status_code == 201
            assert original.read_bytes() == ASCII_STL
            assert list(settings.storage_dir.rglob("*.stl")) == [original]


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


def test_3mf_import_preview_thumbnail_and_original_slicer_settings(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    model = three_mf_model(
        MESH_OBJECT + '<object id="2" type="model"><components>'
        '<component objectid="1" transform="1 0 0 0 1 0 0 0 1 4 0 0"/>'
        '</components></object>',
        '<item objectid="2" transform="0 1 0 -1 0 0 0 0 1 1 2 3"/><item objectid="1"/>',
        unit="centimeter",
    )
    source = three_mf_package(model)
    with TestClient(create_app(settings)) as client:
        imported = upload(client, "Assembly.3MF", source)
        assert imported.status_code == 201, imported.text
        record = imported.json()
        assert record["format"] == "3mf" and record["size_bytes"] == len(source)
        model_url = f"/api/models/{record['id']}"
        assert client.patch(model_url, json={"filename": "Assembly.stl"}).status_code == 422
        renamed = client.patch(model_url, json={"filename": "Fixture.3mf"})
        assert renamed.status_code == 200
        duplicate = upload(client, "Copy.3mf", source)
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "duplicate_3mf"
        assert duplicate.json()["detail"]["existing"] == renamed.json()

    with TestClient(create_app(settings)) as restarted:
        models = restarted.get("/api/models", params={"q": "Fixture"}).json()
        assert models == [renamed.json()]
        image = restarted.get(f"{model_url}/thumbnail")
        assert image.status_code == 200 and image.headers["content-type"] == "image/png"
        with Image.open(BytesIO(image.content)) as thumbnail:
            assert thumbnail.size == (192, 144)
            assert thumbnail.getchannel("A").getbbox() is not None
        preview = restarted.get(f"{model_url}/preview")
        assert preview.status_code == 200 and preview.headers["content-type"] == "model/stl"
        assert unpack_from("<I", preview.content, 80) == (8,)
        assert unpack_from("<3f", preview.content, 84 + 12) == (10.0, 60.0, 30.0)
        assert unpack_from("<3f", preview.content, 84 + 4 * 50 + 12) == (0.0, 0.0, 0.0)

    stored, = settings.storage_dir.glob("*/original.3mf")
    assert stored.read_bytes() == source
    with ZipFile(stored) as archive:
        assert archive.read("Metadata/project_settings.config") == SLICER_SETTINGS


@pytest.mark.parametrize(("extension", "source"), [
    ("stl", BINARY_STL), ("obj", OBJ_TRIANGLE), ("3mf", three_mf_package(three_mf_model())),
])
def test_download_after_rename_preserves_original_bytes(configured, extension, source):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        result = upload(client, f"Original.{extension}", source)
        assert result.status_code == 201
        route = f"/api/models/{result.json()['id']}"
        filename = f"Pièce à imprimer.{extension}"
        assert client.patch(route, json={"filename": filename}).status_code == 200
        download = client.get(route + "/download")
        assert download.status_code == 200
        assert download.content == source
        assert download.headers["content-type"] == "application/octet-stream"
        assert download.headers["content-disposition"] == f"attachment; filename*=UTF-8''{quote(filename)}"
        assert download.headers["cache-control"] == "no-store"
        assert client.delete(route).status_code == 200
        assert client.get(route + "/download").status_code == 404


def test_3mf_production_build_resolves_external_model_parts(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    root = three_mf_model(
        '<object id="2" type="model"><components>'
        '<component objectid="1" p:path="/3D/Objects/Part%20A.model" transform="1 0 0 0 1 0 0 0 1 11 0 0"/>'
        '</components></object>',
        '<item objectid="2"/><item objectid="1" p:path="/3D/Objects/Part%20A.model"/>',
        production=True,
    )
    source = three_mf_package(root, {"3D/Objects/Part A.model": three_mf_model(build="")})
    with TestClient(create_app(settings)) as client:
        imported = upload(client, "Production.3mf", source)
        assert imported.status_code == 201, imported.text
        model_url = f"/api/models/{imported.json()['id']}"
        preview = client.get(f"{model_url}/preview")
        assert preview.status_code == 200
        assert unpack_from("<I", preview.content, 80) == (8,)
        assert unpack_from("<3f", preview.content, 84 + 12) == (11.0, 0.0, 0.0)
        assert client.get(f"{model_url}/thumbnail").status_code == 200


@pytest.mark.parametrize(("archive", "error"), [
    (b"malformed archive", "safe 3MF archive"),
    (three_mf_package(three_mf_model(), {"../outside.config": b"synthetic"}), "unsafe part path"),
    (three_mf_package(three_mf_model(), root="https://example.invalid/model", mode="External"), "internal root"),
    (three_mf_package('<!DOCTYPE model [<!ENTITY test "synthetic">]>' + three_mf_model()), "safe 3MF archive"),
    (three_mf_package('<?xml version="1.0" encoding="unknown"?>' + three_mf_model()), "safe 3MF archive"),
    (three_mf_package(three_mf_model(build='<item objectid="99"/>')), "missing object"),
    (three_mf_package(three_mf_model(MESH_OBJECT.replace('v3="1"', 'v3="99"'))), "missing vertex"),
    (three_mf_package(three_mf_model(
        '<object id="1"><components><component objectid="1"/></components></object>'
    )), "cycle"),
    (three_mf_package(three_mf_model().replace('unit="millimeter"', 'requiredextensions="unknown"')),
     "unsupported extension"),
])
def test_invalid_3mf_leaves_no_files(configured, archive, error):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        response = upload(client, "Invalid.3mf", archive)
        assert response.status_code == 422
        assert error in response.json()["detail"]
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []


@pytest.mark.parametrize(("constant", "limit", "error"), [
    ("MAX_ENTRIES", 2, "package entry limit"),
    ("MAX_EXPANDED_BYTES", 32, "expanded 3MF archive"),
    ("MAX_XML_BYTES", 300, "expanded 3MF model XML"),
    ("MAX_MESH_RECORDS", 7, "7 combined vertices and triangles"),
    ("MAX_TRIANGLES", 3, "exceeds 3 triangles"),
])
def test_3mf_package_limits(configured, monkeypatch, constant, limit, error):
    settings, migration = configured
    command.upgrade(migration, "head")
    monkeypatch.setattr(f"printhoarder.three_mf.{constant}", limit)
    with TestClient(create_app(settings)) as client:
        response = upload(client, "Limited.3mf", three_mf_package(three_mf_model()))
        assert response.status_code == 422
        assert error in response.json()["detail"]
        assert list(settings.storage_dir.iterdir()) == []


@pytest.mark.parametrize(("extension", "source"), [
    ("stl", BINARY_STL),
    ("3mf", three_mf_package(three_mf_model())),
    ("obj", OBJ_TRIANGLE),
])
def test_delete_and_restore_preserve_model_and_catalog_across_restart(configured, extension, source):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        original = upload(client, f"Fixture.{extension}", source).json()
        path = f"/api/models/{original['id']}"
        renamed = client.patch(path, json={"filename": f"Renamed.{extension}"}).json()
        assert client.get(path + "/thumbnail").status_code == 200
        assert client.delete(path).json() == renamed
        assert client.delete(path).json() == renamed
        assert client.delete("/api/models/999").status_code == 404
        assert client.get("/api/models").json() == []
        assert client.get(path + "/preview").status_code == 404
        assert client.get(path + "/thumbnail").status_code == 404
        assert client.patch(path, json={"filename": f"Hidden.{extension}"}).status_code == 404

    stored, = settings.storage_dir.glob(f"*/original.{extension}")
    assert stored.read_bytes() == source
    with TestClient(create_app(settings)) as restarted:
        for query in ("FIXTURE", "renamed"):
            response = restarted.get("/api/models", params={"q": query, "deleted": True})
            assert response.json() == [renamed]
        assert restarted.get("/api/models").json() == []
        assert restarted.post(path + "/restore").json() == renamed
        assert restarted.post(path + "/restore").json() == renamed
        assert restarted.post("/api/models/999/restore").status_code == 404
        assert restarted.get("/api/models", params={"deleted": True}).json() == []
        assert restarted.get("/api/models").json() == [renamed]
        assert restarted.get(path + "/preview").status_code == 200
        assert restarted.get(path + "/thumbnail").status_code == 200
    assert stored.read_bytes() == source


def test_deleted_model_can_be_reimported_and_restore_preserves_name_conflicts(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        first = upload(client, "Fixture.stl").json()
        first_path = f"/api/models/{first['id']}"
        assert client.delete(first_path).status_code == 200
        response = upload(client, "fixture.STL")
        assert response.status_code == 201
        second = response.json()
        assert first["id"] != second["id"]
        assert client.post(first_path + "/restore").status_code == 409
        assert client.get("/api/models", params={"deleted": True}).json() == [first]
        assert client.get("/api/models").json() == [second]
        assert client.delete(f"/api/models/{second['id']}").status_code == 200
        assert client.post(first_path + "/restore").json() == first
        assert client.get("/api/models").json() == [first]
        assert client.get("/api/models", params={"deleted": True}).json() == [second]
    assert [model.read_bytes() for model in settings.storage_dir.glob("*/original.stl")] == [ASCII_STL, ASCII_STL]


def test_permanent_delete_removes_only_selected_trash_models_and_never_reuses_ids(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        kept = upload(client, "Kept.stl", ASCII_STL.replace(b"triangle", b"kept")).json()["id"]
        unselected = upload(client, "Unselected.stl", BINARY_STL).json()["id"]
        stl = upload(client, "Selected.stl").json()["id"]
        three_mf = upload(client, "Selected.3mf", three_mf_package(three_mf_model())).json()["id"]
        assert client.get(f"/api/models/{stl}/thumbnail").status_code == 200
        for model_id in (unselected, stl, three_mf):
            assert client.delete(f"/api/models/{model_id}").status_code == 200
        assert client.post("/api/models/purge", json={"ids": [stl, kept]}).status_code == 409
        assert client.post("/api/models/purge", json={"ids": [True]}).status_code == 422
        assert client.post("/api/models/purge", content=f'{{"ids":[{stl}]}}').status_code == 422
        assert not any(row.get("purge_pending") for row in client.get("/api/models?deleted=true").json())
        assert len(list(settings.storage_dir.glob("*/original.*"))) == 4

        selection = {"ids": [stl, three_mf, stl]}
        assert client.post("/api/models/purge", json=selection).json() == {"removed": [stl, three_mf], "failed": []}
        assert client.get("/api/models?deleted=true").json()[0]["id"] == unselected
        assert client.get("/api/models").json()[0]["id"] == kept
        assert client.post(f"/api/models/{stl}/restore").status_code == 404
        assert not list((settings.data_dir / "thumbnails").rglob("*.png"))
        assert {file.read_bytes() for file in settings.storage_dir.glob("*/original.*")} == {
            ASCII_STL.replace(b"triangle", b"kept"), BINARY_STL,
        }

    command.downgrade(migration, "0003_deleted_at")
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as restarted:
        replacement = upload(restarted, "Selected.stl").json()["id"]
        assert replacement > three_mf
        assert restarted.post("/api/models/purge", json=selection).json() == {"removed": [stl, three_mf], "failed": []}
        assert restarted.get(f"/api/models/{replacement}/preview").content == ASCII_STL


def test_permanent_delete_can_retry_after_original_was_removed(configured, monkeypatch):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        first = upload(client, "Interrupted.stl").json()["id"]
        second = upload(client, "Finished.stl", BINARY_STL).json()["id"]
        for model_id in (first, second):
            assert client.delete(f"/api/models/{model_id}").status_code == 200

        remove_original = purge._remove_original

        def simulate_interruption(storage_dir, model):
            remove_original(storage_dir, model)
            if model.id == first:
                raise OSError("simulated interruption after removing the original")

        with monkeypatch.context() as patch:
            patch.setattr(purge, "_remove_original", simulate_interruption)
            result = client.post("/api/models/purge", json={"ids": [first, second]}).json()
        assert result["removed"] == [second]
        assert [failure["id"] for failure in result["failed"]] == [first]
        assert not list(settings.storage_dir.iterdir())

    with TestClient(create_app(settings)) as restarted:
        pending, = restarted.get("/api/models?deleted=true").json()
        assert pending["id"] == first and pending["purge_pending"] is True
        assert restarted.post(f"/api/models/{first}/restore").status_code == 409
        assert restarted.post("/api/models/purge", json={"ids": [first, second]}).json() == {
            "removed": [first, second], "failed": [],
        }
        assert restarted.get("/api/models?deleted=true").json() == []


def test_permanent_delete_rejects_changed_files_and_preserves_shared_thumbnails(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        first = upload(client, "Original.stl").json()["id"]
        assert client.get(f"/api/models/{first}/thumbnail").status_code == 200
        original, = settings.storage_dir.glob("*/original.stl")
        thumbnail, = (settings.data_dir / "thumbnails").rglob("*.png")
        assert client.delete(f"/api/models/{first}").status_code == 200
        second = upload(client, "Duplicate.stl").json()["id"]
        changed = ASCII_STL.replace(b"triangle", b"changedx")
        original.write_bytes(changed)
        result = client.post("/api/models/purge", json={"ids": [first]}).json()
        assert result["removed"] == [] and result["failed"][0]["id"] == first
        assert original.read_bytes() == changed
        original.write_bytes(ASCII_STL)
        assert client.post("/api/models/purge", json={"ids": [first]}).json()["removed"] == [first]
        assert thumbnail.is_file()
        assert client.get(f"/api/models/{second}/preview").content == ASCII_STL


def test_obj_import_previews_concave_faces_and_preserves_original_bytes(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    source = (
        "\ufeff# Pièce synthétique\r\nmtllib ../../materials.mtl\r\nusemtl synthetic\r\n"
        "v 0 0 0 1 0 0\r\nv 4 0 0\r\nv 4 4 0\r\nv 2 1 0\r\nv 0 4 0\r\nv 0 0 3\r\n"
        "vt 0 0\r\nvn 0 0 1\r\n"
        "f -6/1/1 -5/1/1 -4/1/1 " + "\\\r\n" + "-3/1/1 -2/1/1\r\n"
        "f 2//1 1//1 6//1 # upright face\r\n"
    ).encode()
    with TestClient(create_app(settings)) as client:
        imported = upload(client, "Concave.OBJ", source)
        assert imported.status_code == 201, imported.text
        model = imported.json()
        assert model["format"] == "obj" and model["size_bytes"] == len(source)
        route = f"/api/models/{model['id']}"
        renamed = client.patch(route, json={"filename": "Mesh.obj"})
        assert renamed.status_code == 200
        assert client.patch(route, json={"filename": "Wrong.stl"}).status_code == 422
        duplicate = upload(client, "Duplicate.obj", source)
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"]["code"] == "duplicate_obj"
        assert duplicate.json()["detail"]["existing"] == renamed.json()

    with TestClient(create_app(settings)) as restarted:
        assert restarted.get("/api/models?q=concave").json() == [renamed.json()]
        thumbnail = restarted.get(route + "/thumbnail")
        assert thumbnail.status_code == 200
        with Image.open(BytesIO(thumbnail.content)) as png:
            assert png.size == (192, 144) and png.getchannel("A").getbbox()
        preview = restarted.get(route + "/preview")
        assert preview.headers["content-type"] == "model/stl"
        assert unpack_from("<I", preview.content, 80) == (4,)
        area = 0
        for index in range(3):
            ax, ay, _, bx, by, _, cx, cy, _ = unpack_from("<9f", preview.content, 96 + index * 50)
            twice_area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            assert twice_area > 0
            area += twice_area / 2
        assert area == 10
    original, = settings.storage_dir.glob("*/original.obj")
    assert original.read_bytes() == source


@pytest.mark.parametrize(("source", "error"), [
    (b"v 0 0 0\np 1\n", "no polygon mesh"),
    (OBJ_TRIANGLE.replace(b"f 1 2 3", b"f 1 2 99"), "undefined vertex"),
    (OBJ_TRIANGLE.replace(b"f 1 2 3", b"f 1 2 3/"), "invalid vertex reference"),
    (OBJ_TRIANGLE.replace(b"v 0 0 0", b"v 1e100 0 0"), "supported range"),
    (OBJ_TRIANGLE + b"call sibling.obj\n", "script directives"),
    (OBJ_TRIANGLE + b"#" + b"x" * (32 * 1024), "line limit"),
])
def test_invalid_obj_is_not_saved(configured, source, error):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        response = upload(client, "Invalid.obj", source)
        assert response.status_code == 422
        assert error in response.json()["detail"]
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []


def test_large_stl_previews_after_the_upload_limit_is_lowered(configured, monkeypatch):
    settings, migration = configured
    command.upgrade(migration, "head")
    faces = 250_000
    source = BINARY_STL[:80] + pack("<I", faces) + BINARY_STL[84:] * faces
    assert len(source) > 10 * MIB
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/import-options")
        assert response.json() == {"max_upload_bytes": DEFAULT_UPLOAD_MIB * MIB}
        assert response.headers["cache-control"] == "no-store"
        imported = upload(client, "Large.stl", source)
        assert imported.status_code == 201, imported.text
        route = f"/api/models/{imported.json()['id']}"

    monkeypatch.setenv("PRINTHOARDER_MAX_UPLOAD_MIB", "1")
    smaller_limit = Settings.from_environment()
    with TestClient(create_app(smaller_limit)) as restarted:
        assert restarted.get("/api/import-options").json() == {"max_upload_bytes": MIB}
        assert restarted.get(route + "/preview").content == source
        assert restarted.get(route + "/thumbnail").status_code == 200
        assert upload(restarted, "TooLarge.stl", source).status_code == 413
        chunked = restarted.post("/api/models", content=iter((b"#" * MIB, b"x")), headers={
            "content-type": "application/octet-stream", "x-filename": "Chunked.obj",
        })
        assert chunked.status_code == 413 and "1 MiB" in chunked.json()["detail"]
        assert restarted.get("/api/models").json() == [imported.json()]
    original, = settings.storage_dir.glob("*/original.stl")
    assert original.read_bytes() == source


def test_interrupted_upload_can_be_retried(configured, monkeypatch):
    settings, migration = configured
    command.upgrade(migration, "head")

    async def interrupted_stream(_request):
        yield ASCII_STL[:40]
        raise ClientDisconnect()

    with TestClient(create_app(settings)) as client:
        with monkeypatch.context() as patch:
            patch.setattr(Request, "stream", interrupted_stream)
            for _ in range(2):
                assert upload(client, "Retry.stl").status_code == 400
        assert client.get("/api/models").json() == []
        assert list(settings.storage_dir.iterdir()) == []

        imported = upload(client, "Retry.stl")
        assert imported.status_code == 201
        assert client.get("/api/models").json() == [imported.json()]
        stored, = settings.storage_dir.glob("*/original.stl")
        assert stored.read_bytes() == ASCII_STL


def test_configured_500_mib_upload_limit(configured, monkeypatch):
    _, migration = configured
    monkeypatch.setenv("PRINTHOARDER_MAX_UPLOAD_MIB", "500")
    settings = Settings.from_environment()
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/import-options").json() == {"max_upload_bytes": 500 * MIB}
        oversized = client.post("/api/models", headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(500 * MIB + 1),
            "X-Filename": "TooLarge.stl",
        })
        assert oversized.status_code == 413
        assert "500 MiB" in oversized.json()["detail"]
        assert client.get("/api/models").json() == []


@pytest.mark.parametrize("value", ["0", "501", "abc"])
def test_invalid_upload_limit_setting(monkeypatch, value):
    monkeypatch.setenv("PRINTHOARDER_MAX_UPLOAD_MIB", value)
    with pytest.raises(ValueError, match="PRINTHOARDER_MAX_UPLOAD_MIB"):
        Settings.from_environment()


@pytest.mark.parametrize(("extension", "source", "dimensions", "triangles", "unit"), [
    ("stl", BINARY_STL, [1, 1, 0], 1, None),
    ("obj", OBJ_TRIANGLE, [1, 1, 0], 1, None),
    ("3mf", three_mf_package(three_mf_model(unit="centimeter")), [20, 30, 10], 4, "mm"),
])
def test_model_details_measure_geometry_and_report_known_units(configured, extension, source, dimensions, triangles, unit):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        imported = upload(client, f"Details.{extension}", source)
        assert imported.status_code == 201
        path = f"/api/models/{imported.json()['id']}"
        assert client.patch(path, json={"filename": f"Renamed.{extension}"}).status_code == 200
        details = client.get(path + "/details")
        assert details.status_code == 200
        assert details.headers["cache-control"] == "no-store"
        assert details.json() == {"attribution": {"creators": [], "licenses": []}, "triangle_count": triangles, "dimensions": dimensions, "unit": unit}
        assert client.delete(path).status_code == 200
        assert client.get(path + "/details").status_code == 404


def test_import_3mf_with_more_than_256_mib_of_expanded_xml(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    data = BytesIO()
    with ZipFile(BytesIO(three_mf_package(""))) as template, ZipFile(data, "w", ZIP_DEFLATED) as archive:
        for name in template.namelist():
            if name != "3D/3dmodel.model":
                archive.writestr(name, template.read(name))
        with archive.open("3D/3dmodel.model", "w") as part:
            block = (b"<!--" + b"x" * 4089 + b"-->") * 256
            for _ in range(256):
                part.write(block)
            part.write(three_mf_model().encode())
    with TestClient(create_app(settings)) as client:
        imported = upload(client, "Expanded.3mf", data.getvalue())
        assert imported.status_code == 201, imported.text
        details = client.get(f"/api/models/{imported.json()['id']}/details")
        assert details.json()["triangle_count"] == 4
    stored, = settings.storage_dir.glob("*/original.3mf")
    assert stored.read_bytes() == data.getvalue()


def test_large_multicolor_3mf_imports_past_the_previous_xml_and_triangle_limits(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    materials = ('<basematerials id="2"><base name="red" displaycolor="#FF0000"/>'
                 '<base name="green" displaycolor="#00FF00"/><base name="blue" displaycolor="#0000FF"/></basematerials>')
    face = '<triangle v1="0" v2="2" v3="1" pid="2" p1="0" p2="1" p3="2"/>\n'
    faces = 450_000
    instances = 5
    model = three_mf_model(
        materials + MESH_OBJECT.replace('<triangle v1="0" v2="2" v3="1"/>', face * faces),
        build='<item objectid="1"/>' * instances,
    )
    assert len(model.encode()) > 24 * MIB
    source = three_mf_package(model)
    with TestClient(create_app(settings)) as client:
        imported = upload(client, "Large multicolor.3mf", source)
        assert imported.status_code == 201, imported.text
        details = client.get(f"/api/models/{imported.json()['id']}/details")
        assert details.json() == {"attribution": {"creators": [], "licenses": []}, "triangle_count": (faces + 3) * instances, "dimensions": [2, 3, 1], "unit": "mm"}
    stored, = settings.storage_dir.glob("*/original.3mf")
    assert stored.read_bytes() == source


def test_backup_restores_catalog_states_and_originals_into_a_new_library(configured, tmp_path):
    settings, migration = configured
    command.upgrade(migration, "head")
    source_3mf = three_mf_package(three_mf_model())
    backup = tmp_path / "verified backup"
    with TestClient(create_app(settings)) as client:
        model = upload(client, "Original.3mf", source_3mf).json()
        rename = client.patch(f"/api/models/{model['id']}", json={"filename": "Renamed.3mf"}).json()
        trashed = upload(client, "Deleted.stl", BINARY_STL).json()
        assert client.delete(f"/api/models/{trashed['id']}").status_code == 200
        pending = upload(client, "Pending.obj", OBJ_TRIANGLE).json()
        assert client.delete(f"/api/models/{pending['id']}").status_code == 200
        engine = create_engine(settings.database_url)
        try:
            with Session(engine) as session:
                record = session.get(CatalogModel, pending["id"])
                (settings.storage_dir / record.storage_path).unlink()
                record.purge_pending = True
                session.commit()
        finally:
            engine.dispose()
        assert client.get(f"/api/models/{model['id']}/thumbnail").status_code == 200
        assert create_backup(settings, backup) == (3, 2)
        assert client.get("/api/models").json() == [rename]

    assert set(item.name for item in backup.iterdir()) == {"backup.json", "catalog.sqlite3", "library"}
    assert verify_backup(backup) == (3, 2)
    restored_location = tmp_path / "restored data"
    assert restore_backup(backup, restored_location) == (3, 2)
    with pytest.raises(FileExistsError):
        restore_backup(backup, restored_location)
    with TestClient(create_app(Settings(restored_location))) as restored:
        assert restored.get("/api/models").json() == [rename]
        recoverable = {row["id"]: row for row in restored.get("/api/models?deleted=true").json()}
        assert recoverable[trashed["id"]] == trashed
        assert recoverable[pending["id"]]["purge_pending"] is True
        assert restored.get(f"/api/models/{model['id']}/details").status_code == 200
        assert restored.post(f"/api/models/{trashed['id']}/restore").status_code == 200
        assert restored.get(f"/api/models/{trashed['id']}/preview").content == BINARY_STL
    original, = (restored_location / "library").glob("*/original.3mf")
    assert original.read_bytes() == source_3mf


def test_backup_rejects_modified_originals_and_unsafe_catalog_paths(configured, tmp_path):
    settings, migration = configured
    command.upgrade(migration, "head")
    backup, destination = tmp_path / "backup", tmp_path / "new-library"
    outside = tmp_path / "outside.stl"
    outside.write_bytes(ASCII_STL)
    with TestClient(create_app(settings)) as client:
        assert upload(client, "Safe.stl").status_code == 201
        assert create_backup(settings, backup) == (1, 1)
    copied, = (backup / "library").glob("*/original.stl")
    copied.write_bytes(ASCII_STL.replace(b"triangle", b"TRIANGLE"))
    with pytest.raises(ValueError, match="catalog hash"):
        verify_backup(backup)
    with pytest.raises(ValueError, match="catalog hash"):
        restore_backup(backup, destination)
    assert not destination.exists()

    catalog = backup / "catalog.sqlite3"
    engine = create_engine(Settings(backup).database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE catalog_models SET storage_path = '../outside.stl'"))
    finally:
        engine.dispose()
    with pytest.raises(ValueError, match="manifest hash"):
        verify_backup(backup)
    manifest = backup / "backup.json"
    info = json.loads(manifest.read_text())
    info["catalog_sha256"] = sha256(catalog.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="unsafe model path"):
        restore_backup(backup, destination)
    assert not destination.exists() and outside.read_bytes() == ASCII_STL


def test_busy_restore_rejects_overlapping_writes(configured, monkeypatch):
    from threading import Event

    settings, migration = configured
    command.upgrade(migration, "head")
    entered, release = Event(), Event()
    recover = backup_web._recover_archive

    def paused(*args):
        entered.set()
        assert release.wait(10)
        return recover(*args)

    monkeypatch.setattr(backup_web, "_recover_archive", paused)
    with TestClient(create_app(settings)) as client, ThreadPoolExecutor() as pool:
        upload(client, "Existing.stl").raise_for_status()
        url = client.post("/api/backup/prepare", json={}).json()["download_url"]
        archive = client.get(url).content
        headers = {"Content-Type": "application/zip", "X-PrintHoarder-Restore": "replace"}
        future = pool.submit(client.post, "/api/backup/restore", content=archive, headers=headers)
        try:
            assert entered.wait(10)
            assert upload(client, "Concurrent.stl", BINARY_STL).status_code == 409
        finally:
            release.set()
        assert future.result().status_code == 201


def test_browser_backup_replaces_default_and_survives_restart(configured):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        original = upload(client, "Original.stl", BINARY_STL).json()
        deleted = upload(client, "Deleted.stl").json()
        model = f"/api/models/{original['id']}"
        assert client.delete(f"/api/models/{deleted['id']}").status_code == 200
        prepared = client.post("/api/backup/prepare", json={}, headers={"X-PrintHoarder-Theme": "dark"})
        assert prepared.status_code == 201
        url = prepared.json()["download_url"]
        download = client.get(url)
        assert download.status_code == 200
        assert download.headers["content-type"] == "application/zip"
        assert "attachment" in download.headers["content-disposition"]
        assert client.get(url).status_code == 404
        client.patch(model, json={"filename": "Changed.stl"}).raise_for_status()
        upload(client, "Later.obj", OBJ_TRIANGLE).raise_for_status()
        assert client.post("/api/backup/restore", content=download.content, headers={"Content-Type": "application/zip"}).status_code == 409

        restored = client.post("/api/backup/restore", content=download.content, headers={"Content-Type": "application/zip", "X-PrintHoarder-Restore": "replace"})
        assert restored.status_code == 201
        recovery = restored.json()
        assert recovery["catalog_entries"] == recovery["model_files"] == 2
        assert recovery["theme"] == "dark"
        assert recovery["id"] == "original"
        selected = {}
        trash = {**selected, "deleted": "true"}
        assert client.get("/api/health", params=selected).status_code == 200
        assert client.get("/api/models", params=selected).json() == [original]
        assert client.get("/api/models", params=trash).json() == [deleted]
        assert client.get(model + "/preview", params=selected).content == BINARY_STL
        recovered_file = client.get(model + "/download", params=selected)
        assert recovered_file.content == BINARY_STL
        assert recovered_file.headers["content-disposition"].endswith("Original.stl")
        assert client.get(model + "/download").headers["content-disposition"].endswith("Original.stl")
        assert client.get(model + "/thumbnail", params=selected).headers["content-type"] == "image/png"
        assert client.get(model + "/details", params=selected).json()["triangle_count"] == 1
        assert client.delete(model, params=selected).status_code == 200
        assert client.get("/api/models", params=selected).json() == []
        assert client.get("/api/models").json() == []
        exported = client.post("/api/backup/prepare", params=selected, json={})
        assert exported.status_code == 201
        assert client.get(exported.json()["download_url"]).status_code == 200

    with TestClient(create_app(settings)) as restarted:
        options = restarted.get("/api/libraries").json()["libraries"]
        assert [entry["id"] for entry in options] == ["original"]
        assert len(restarted.get("/api/models", params=trash).json()) == 2
        assert restarted.get("/api/models", params={"library": "0" * 32}).status_code == 404


@pytest.mark.parametrize("entry", ["../escape.stl", "library/../../escape.stl"])
def test_browser_restore_rejects_unsafe_archive_paths(configured, entry):
    settings, migration = configured
    command.upgrade(migration, "head")
    archive = BytesIO()
    with ZipFile(archive, "w") as output:
        output.writestr("backup.json", "{}")
        output.writestr("catalog.sqlite3", "bad catalog")
        output.writestr(entry, ASCII_STL)
    with TestClient(create_app(settings)) as client:
        model = upload(client, "Safe.stl").json()
        response = client.post("/api/backup/restore", content=archive.getvalue(), headers={"Content-Type": "application/zip", "X-PrintHoarder-Restore": "replace"})
        assert response.status_code == 422
        assert client.get("/api/libraries").json()["libraries"] == [{"id": "original", "created_at": None}]
        assert client.get("/api/models").json() == [model]
    assert not (settings.data_dir / "restored-libraries").exists()
    assert not list((settings.data_dir / ".browser-backups").iterdir())


def test_browser_restore_rejects_an_oversized_stream(configured, monkeypatch):
    settings, _ = configured
    monkeypatch.setattr(backup_web, "MAX_BACKUP_BYTES", 128)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/backup/restore", content=iter((b"a" * 64, b"b" * 65)),
            headers={"Content-Type": "application/zip", "X-PrintHoarder-Restore": "replace"},
        )
        assert response.status_code == 413
        assert not list((settings.data_dir / ".browser-backups").iterdir())

@pytest.mark.parametrize(("extension", "source"), [
    ("obj", b"# Author: Ada Example\n# SPDX-License-Identifier: CC0-1.0\n" + OBJ_TRIANGLE),
    ("stl", b"Creator: Ada Example; License: CC0-1.0".ljust(80, b"\0") + BINARY_STL[80:]),
    ("3mf", three_mf_package(three_mf_model().replace("<resources>",
        '<metadata name="Designer">Ada Example</metadata><metadata name="LicenseTerms">CC0-1.0</metadata>'
        '<metadata name="Application">Other</metadata><resources>'))),
])
def test_embedded_attribution_and_import_time(configured, extension, source):
    settings, migration = configured
    command.upgrade(migration, "head")
    with TestClient(create_app(settings)) as client:
        imported = upload(client, f"test.{extension}", source).json()
        route = f"/api/models/{imported['id']}"
        assert imported["imported_at"].endswith("Z")
        assert imported["size_bytes"] == len(source)
        assert client.patch(route, json={"filename": f"renamed.{extension}"}).json()["imported_at"] == imported["imported_at"]
        assert client.get(route + "/details").json()["attribution"] == {
            "creators": ["Ada Example"], "licenses": ["CC0-1.0"]}
        assert client.get(route + "/download").content == source
