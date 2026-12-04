"""Package local snapshots for the browser and open recovered libraries."""

from asyncio import Semaphore
from contextlib import closing
from hashlib import file_digest
from datetime import datetime, timezone
from os import fsync
from pathlib import Path
from re import fullmatch
from shutil import copyfileobj
import json
import sqlite3
from stat import S_ISLNK
from struct import Struct
from tempfile import TemporaryDirectory, mkdtemp
from time import time
from uuid import uuid4
from zipfile import BadZipFile, LargeZipFile, ZIP_STORED, ZipFile

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .backup import CATALOG, MANIFEST, MODELS, _catalog_connection, _model_paths, create_backup, verify_backup
from .config import Settings

ORIGINAL = "original"
RESTORE_MARKER = ".restored"
MAX_BACKUP_BYTES = 2 * 1024**3 - 1
MAX_ENTRIES = 40_000
MAX_DIRECTORY_BYTES = 8 * 1024**2
ZIP_END = Struct("<4s4H2IH")
ZIP_SIZE_ERROR = "This backup exceeds the 2 GiB browser backup limit."
DOWNLOAD_ERROR = "Could not prepare the backup. Check catalog and storage access and available disk space."
RESTORE_ERROR = "Could not restore the backup. Check available disk space and storage access."
ARCHIVE_ERROR = "Choose a complete ZIP backup downloaded from PrintHoarder."


def _libraries_root(base: Settings) -> Path:
    return base.data_dir / "restored-libraries"


def library_settings(base: Settings, library: str) -> Settings:
    if library == ORIGINAL:
        return base
    if not fullmatch(r"[0-9a-f]{32}", library):
        raise HTTPException(404, "Library not found. Choose a library in Settings.")
    directory = _libraries_root(base) / library
    catalog = directory / CATALOG
    models = directory / MODELS
    if catalog.resolve() != catalog or models.resolve() != models or not catalog.is_file() or not models.is_dir():
        raise HTTPException(404, "Library not found. Choose a library in Settings.")
    return Settings(directory, directory / MODELS, base.max_upload_mib)


def _check_directory(path: Path) -> None:
    size = path.stat().st_size
    if size > MAX_BACKUP_BYTES:
        raise ValueError(ZIP_SIZE_ERROR)
    with path.open("rb") as source:
        offset = max(0, size - ZIP_END.size - 65535)
        source.seek(offset)
        tail = source.read()
    end = tail.rfind(b"PK\x05\x06")
    if end < 0 or end + ZIP_END.size > len(tail):
        raise ValueError(ARCHIVE_ERROR)
    _, disk, central_disk, disk_entries, total, length, start, comment = ZIP_END.unpack_from(tail, end)
    if total > MAX_ENTRIES or length > MAX_DIRECTORY_BYTES:
        raise ValueError("This backup has too many file entries for browser recovery. Use the local backup commands.")
    if (
        disk or central_disk or disk_entries != total or total < 2
        or start + length != offset + end
        or end + ZIP_END.size + comment != len(tail)
    ):
        raise ValueError(ARCHIVE_ERROR)


def _make_archive(settings: Settings, work: Path, theme: str | None = None) -> str:
    for old in work.glob("ready-*.zip"):
        try:
            if fullmatch(r"ready-[0-9a-f]{32}\.zip", old.name) and time() - old.lstat().st_mtime > 3600:
                old.unlink(missing_ok=True)
        except FileNotFoundError:
            continue
    token = uuid4().hex
    with TemporaryDirectory(dir=work, prefix="backup-") as temporary:
        stage = Path(temporary)
        snapshot = stage / "snapshot"
        create_backup(settings, snapshot)
        if theme in ("light", "dark", "system"):
            manifest = snapshot / MANIFEST
            info = json.loads(manifest.read_text(encoding="utf-8"))
            info["theme"] = theme
            manifest.write_text(json.dumps(info), encoding="utf-8")
        files = [file for file in snapshot.rglob("*") if file.is_file()]
        if len(files) > MAX_ENTRIES:
            raise ValueError("This library has too many files for browser backup. Use the local backup commands.")
        if sum(file.stat().st_size for file in files) > MAX_BACKUP_BYTES:
            raise ValueError(f"{ZIP_SIZE_ERROR} Use the local backup commands.")
        packed = stage / "backup.zip"
        with ZipFile(packed, "x", compression=ZIP_STORED, allowZip64=False) as archive:
            for file in files:
                archive.write(file, file.relative_to(snapshot).as_posix())
        _check_directory(packed)
        packed.rename(work / f"ready-{token}.zip")
    return token


def _recover_archive(base: Settings, upload: Path, staging: Path) -> dict[str, str | int]:
    _check_directory(upload)
    staging.mkdir()
    (staging / MODELS).mkdir()
    seen: set[str] = set()
    with ZipFile(upload) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES or sum(entry.file_size for entry in entries) > MAX_BACKUP_BYTES:
            raise ValueError(ARCHIVE_ERROR)
        for entry in entries:
            name = entry.orig_filename
            if (
                entry.is_dir() or S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1
                or entry.compress_type != ZIP_STORED or entry.compress_size != entry.file_size
                or (name not in (MANIFEST, CATALOG) and not name.startswith(MODELS + "/"))
            ):
                raise ValueError(ARCHIVE_ERROR)
            target = _model_paths(name, staging, seen)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, target.open("xb") as output:
                copyfileobj(source, output, 1024 * 1024)
                output.flush()
                fsync(output.fileno())
    entries, files = verify_backup(staging)
    if len(seen) != files + 2:
        raise ValueError(ARCHIVE_ERROR)
    theme = json.loads((staging / MANIFEST).read_text(encoding="utf-8")).get("theme")
    storage = base.storage_dir
    assert storage is not None
    # Publish all verified bytes before SQLite atomically replaces the catalog.
    # Never overwrite a destination file, including a destination-only original.
    created: list[Path] = []
    publishing = False
    with closing(_catalog_connection(base.data_dir / CATALOG)) as current:
        current_paths = {row[0]: (row[1], row[2]) for row in current.execute(
            "SELECT id, storage_path, sha256 FROM catalog_models"
        )}
    try:
        with closing(_catalog_connection(staging / CATALOG, "rw")) as snapshot:
            rows = snapshot.execute("SELECT id, storage_path, format, sha256 FROM catalog_models").fetchall()
            for model_id, relative, fmt, digest in rows:
                if fmt not in ("stl", "obj", "3mf"):
                    raise ValueError("Unsupported model format in backup.")
                source = staging / MODELS / relative
                old_path, old_digest = current_paths.get(model_id, (relative, None))
                reuse = old_path if old_digest == digest else relative
                target = _model_paths(reuse, storage, set())
                if source.is_file() and target.is_file() and target.stat().st_size == source.stat().st_size:
                    with target.open("rb") as stream:
                        if file_digest(stream, "sha256").hexdigest() == digest:
                            if relative != reuse:
                                snapshot.execute("UPDATE catalog_models SET storage_path=? WHERE id=?", (reuse, model_id))
                            continue
                directory = Path(mkdtemp(prefix="model-", dir=storage))
                created.append(directory)
                target = directory / f"original.{fmt}"
                if source.is_file():
                    with source.open("rb") as stream, target.open("xb") as output:
                        copyfileobj(stream, output)
                        output.flush()
                        fsync(output.fileno())
                snapshot.execute("UPDATE catalog_models SET storage_path=? WHERE id=?",
                                 (target.relative_to(storage).as_posix(), model_id))
            snapshot.commit()
            with closing(_catalog_connection(base.data_dir / CATALOG, "rw")) as live:
                publishing = True
                snapshot.backup(live)
    except Exception:
        if not publishing:
            for directory in created:
                for child in directory.iterdir():
                    child.unlink()
                directory.rmdir()
        raise
    return {"id": ORIGINAL, "catalog_entries": entries, "model_files": files,
            **({"theme": theme} if theme in ("light", "dark", "system") else {})}


def install_backup_routes(app: FastAPI, base: Settings) -> None:
    operations = Semaphore(1)
    work = base.data_dir / ".browser-backups"

    # The Docker service runs one ASGI worker. Reject overlapping mutations
    # during replacement, including imports already streaming their bodies.
    writers = 0
    replacing = False

    @app.middleware("http")
    async def exclusive_restore(request: Request, call_next):
        nonlocal writers, replacing
        if request.method not in ("POST", "PATCH", "PUT", "DELETE"):
            return await call_next(request)
        restore = request.url.path.rstrip("/") == "/api/backup/restore"
        if replacing or (restore and writers):
            return JSONResponse({"detail": "A Library write is in progress. Retry when it finishes."}, status_code=409)
        writers += 1
        if restore:
            replacing = True
        try:
            return await call_next(request)
        finally:
            writers -= 1
            if restore:
                replacing = False

    def work_directory() -> None:
        work.mkdir(parents=True, exist_ok=True)
        if work.resolve() != work:
            raise ValueError("The backup workspace is linked.")

    @app.get("/api/libraries")
    def libraries(response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        recovered = []
        for directory in _libraries_root(base).glob("*"):
            try:
                library_settings(base, directory.name)
                if directory.name == ORIGINAL:
                    continue
                created = datetime.fromtimestamp((directory / RESTORE_MARKER).stat().st_mtime, timezone.utc)
            except (HTTPException, OSError):
                continue
            recovered.append({"id": directory.name, "created_at": created.isoformat()})
        recovered.sort(key=lambda library: library["created_at"], reverse=True)
        return {"libraries": [{"id": ORIGINAL, "created_at": None}, *recovered], "max_backup_bytes": MAX_BACKUP_BYTES}

    @app.post("/api/backup/prepare", status_code=201)
    async def prepare(request: Request, library: str = ORIGINAL) -> dict[str, str]:
        if request.headers.get("content-type") != "application/json":
            raise HTTPException(415, "Use the Settings backup action.")
        settings = library_settings(base, library)
        try:
            async with operations:
                await run_in_threadpool(work_directory)
                token = await run_in_threadpool(_make_archive, settings, work, request.headers.get("x-printhoarder-theme"))
        except (ValueError, LargeZipFile) as error:
            raise HTTPException(422, str(error)) from None
        except (OSError, sqlite3.Error):
            raise HTTPException(503, DOWNLOAD_ERROR) from None
        return {"download_url": f"/api/backup/download/{token}"}

    @app.get("/api/backup/download/{token}")
    def download(token: str) -> FileResponse:
        if not fullmatch(r"[0-9a-f]{32}", token):
            raise HTTPException(404, "Prepared backup not found.")
        temporary = None
        try:
            work_directory()
            temporary = TemporaryDirectory(dir=work, prefix="download-")
            packed = Path(temporary.name) / "backup.zip"
            ready = work / f"ready-{token}.zip"
            if ready.resolve() != ready:
                raise ValueError(DOWNLOAD_ERROR)
            ready.rename(packed)
        except FileNotFoundError:
            if temporary is not None:
                temporary.cleanup()
            raise HTTPException(404, "Prepared backup not found. Create another backup in Settings.") from None
        except (ValueError, OSError):
            if temporary is not None:
                temporary.cleanup()
            raise HTTPException(503, DOWNLOAD_ERROR) from None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
        return FileResponse(
            packed, media_type="application/zip", filename=f"PrintHoarder-backup-{stamp}.zip",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            background=BackgroundTask(temporary.cleanup),
        )

    @app.post("/api/backup/restore", status_code=201)
    async def restore(request: Request) -> dict[str, str | int]:
        if request.headers.get("content-type") != "application/zip":
            raise HTTPException(415, "Choose a PrintHoarder ZIP backup.")
        if request.headers.get("x-printhoarder-restore") != "replace":
            raise HTTPException(409, "Refresh Settings and confirm replacement of the default Library.")
        try:
            async with operations:
                await run_in_threadpool(work_directory)
                with TemporaryDirectory(dir=work, prefix="restore-") as temporary:
                    root = Path(temporary)
                    upload = root / "upload.zip"
                    size = 0
                    with upload.open("xb") as file:
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > MAX_BACKUP_BYTES:
                                raise HTTPException(413, ZIP_SIZE_ERROR)
                            await run_in_threadpool(file.write, chunk)
                    return await run_in_threadpool(_recover_archive, base, upload, root / "library")
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except (BadZipFile, EOFError, sqlite3.Error):
            raise HTTPException(422, ARCHIVE_ERROR) from None
        except OSError:
            raise HTTPException(503, RESTORE_ERROR) from None
