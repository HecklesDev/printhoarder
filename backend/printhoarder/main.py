from asyncio import Semaphore
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Annotated, NamedTuple
from urllib.parse import quote, unquote

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import __version__
from .backup_web import ORIGINAL, install_backup_routes, library_settings
from .config import Settings
from .database import catalog_engine, check_schema
from .library import (
    DuplicateModel,
    ModelNotFound,
    ModelPurgePending,
    ModelRecord,
    NameCollision,
    VerifiedModel,
    import_model,
    list_models,
    read_verified_model,
    rename_model,
    set_model_deleted,
)
from .mesh_details import MeshDetails, measure_mesh
from .model_files import preview_mesh, validate_filename
from .purge import ActiveModelSelected, PurgeResult, purge_models
from .thumbnails import get_thumbnail

logger = logging.getLogger("uvicorn.error")
MODEL_MEDIA_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class RenameRequest(BaseModel):
    filename: str = Field(max_length=255)


class PurgeRequest(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]] = Field(min_length=1, max_length=100)


class LibraryContext(NamedTuple):
    engine: Engine
    storage_dir: Path
    thumbnail_cache: Path


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    engine = catalog_engine(settings)
    storage_dir = settings.storage_dir
    assert storage_dir is not None
    original = LibraryContext(engine, storage_dir, settings.data_dir / "thumbnails")
    model_slots = Semaphore(2)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        storage_dir.mkdir(parents=True, exist_ok=True)
        logger.info("PrintHoarder %s started", __version__)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="PrintHoarder",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    def select_library(library: Annotated[str, Query(max_length=32)] = ORIGINAL):
        if library == ORIGINAL:
            yield original
            return
        selected = library_settings(settings, library)
        selected_engine = catalog_engine(selected)
        assert selected.storage_dir is not None
        try:
            yield LibraryContext(selected_engine, selected.storage_dir, selected.data_dir / "thumbnails")
        finally:
            selected_engine.dispose()

    LibrarySelection = Annotated[LibraryContext, Depends(select_library)]

    def catalog_ready(ctx: LibraryContext) -> bool:
        try:
            return check_schema(ctx.engine)
        except SQLAlchemyError:
            return False

    def require_catalog(ctx: LibrarySelection) -> LibraryContext:
        if not catalog_ready(ctx):
            raise HTTPException(503, "Catalog unavailable. Check the database and migrations.")
        return ctx

    ReadyLibrary = Annotated[LibraryContext, Depends(require_catalog)]

    @app.get("/api/health")
    def health(response: Response, ctx: LibrarySelection) -> dict[str, str]:
        response.headers["Cache-Control"] = "no-store"
        if not catalog_ready(ctx):
            response.status_code = 503
            return {"status": "degraded", "version": __version__}
        return {"status": "ok", "version": __version__}

    @app.get("/api/version")
    def version() -> dict[str, str]:
        return {"name": "PrintHoarder", "version": __version__}

    @app.get("/api/import-options")
    def import_options(response: Response) -> dict[str, int]:
        response.headers["Cache-Control"] = "no-store"
        return {"max_upload_bytes": settings.max_upload_bytes}

    @app.get("/api/models")
    def models(ctx: ReadyLibrary, q: Annotated[str, Query(max_length=255)] = "", deleted: bool = False) -> list[ModelRecord]:
        try:
            return list_models(ctx.engine, q.strip(), deleted=deleted)
        except SQLAlchemyError:
            logger.error("Catalog query failed")
            raise HTTPException(503, "Catalog unavailable.") from None

    def stored_model(ctx: LibraryContext, model_id: int) -> VerifiedModel:
        try:
            return read_verified_model(ctx.engine, ctx.storage_dir, model_id)
        except ModelNotFound:
            raise HTTPException(404, "Model not found.") from None
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            raise HTTPException(404, "The stored model file is unavailable.") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except (OSError, SQLAlchemyError):
            logger.error("Stored model read failed")
            raise HTTPException(503, "Could not read the stored model.") from None

    def model_preview(ctx: LibraryContext, model_id: int) -> bytes:
        model = stored_model(ctx, model_id)
        return preview_mesh(model.data, model.format)

    @app.get(
        "/api/models/{model_id}/preview",
        response_class=Response,
        responses={200: {"content": {"model/stl": {"schema": {"type": "string", "format": "binary"}}}}},
    )
    async def preview(model_id: int, ctx: ReadyLibrary) -> Response:
        async with model_slots:
            try:
                mesh = await run_in_threadpool(model_preview, ctx, model_id)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return Response(mesh, media_type="model/stl", headers=MODEL_MEDIA_HEADERS)

    async def reserve_download_slot():
        async with model_slots:
            yield

    @app.get("/api/models/{model_id}/download", response_class=Response, dependencies=[Depends(reserve_download_slot)])
    async def download(model_id: int, ctx: ReadyLibrary) -> Response:
        model = await run_in_threadpool(stored_model, ctx, model_id)
        try:
            validate_filename(model.filename, expected_format=model.format)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return Response(model.data, media_type="application/octet-stream", headers={
            **MODEL_MEDIA_HEADERS,
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(model.filename, safe='')}",
        })

    def model_details(ctx: LibraryContext, model_id: int) -> MeshDetails:
        model = stored_model(ctx, model_id)
        return measure_mesh(model.data, model.format)

    @app.get("/api/models/{model_id}/details")
    async def details(model_id: int, response: Response, ctx: ReadyLibrary) -> MeshDetails:
        response.headers["Cache-Control"] = "no-store"
        async with model_slots:
            try:
                return await run_in_threadpool(model_details, ctx, model_id)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None

    def model_thumbnail(ctx: LibraryContext, model_id: int) -> bytes:
        model = stored_model(ctx, model_id)
        return get_thumbnail(model.data, ctx.thumbnail_cache, model.format)

    @app.get(
        "/api/models/{model_id}/thumbnail",
        response_class=Response,
        responses={200: {"content": {"image/png": {"schema": {"type": "string", "format": "binary"}}}}},
    )
    async def thumbnail(model_id: int, ctx: ReadyLibrary) -> Response:
        async with model_slots:
            try:
                png = await run_in_threadpool(model_thumbnail, ctx, model_id)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            except OSError:
                logger.error("Model thumbnail render failed")
                raise HTTPException(503, "Could not render the model thumbnail.") from None
        return Response(png, media_type="image/png", headers=MODEL_MEDIA_HEADERS)

    @app.post(
        "/api/models",
        status_code=201,
        responses={409: {"description": "An exact duplicate or a filename conflict."}},
    )
    async def upload(
        request: Request, x_filename: Annotated[str, Header(max_length=765)], ctx: ReadyLibrary
    ) -> ModelRecord:
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "application/octet-stream":
            raise HTTPException(415, "Send one STL, 3MF, or OBJ file as application/octet-stream.")
        try:
            filename = unquote(x_filename, errors="strict")
            model_format = validate_filename(filename)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

        limit = settings.max_upload_bytes
        too_large = f"The model file exceeds the {settings.max_upload_mib} MiB upload limit."
        declared_size = request.headers.get("content-length", "")
        if declared_size.isascii() and declared_size.isdecimal():
            digits = declared_size.lstrip("0") or "0"
            if len(digits) > len(str(limit)) or int(digits) > limit:
                raise HTTPException(413, too_large)
        try:
            async with model_slots:
                data = bytearray()
                async for chunk in request.stream():
                    if len(data) + len(chunk) > limit:
                        raise HTTPException(413, too_large)
                    data.extend(chunk)
                return await run_in_threadpool(import_model, ctx.engine, ctx.storage_dir, filename, model_format, data)
        except ClientDisconnect:
            raise HTTPException(400, "The model upload was interrupted. Retry the file.") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except DuplicateModel as exc:
            raise HTTPException(409, {
                "code": f"duplicate_{model_format}",
                "message": f"This {model_format.upper()} is already in your library.",
                "existing": exc.existing.model_dump(mode="json"),
            }) from None
        except NameCollision as exc:
            raise HTTPException(409, str(exc)) from None
        except (OSError, SQLAlchemyError):
            logger.error("Model import failed")
            raise HTTPException(503, "Could not save the model. Check catalog and storage access.") from None

    @app.patch("/api/models/{model_id}")
    def rename(model_id: int, change: RenameRequest, ctx: ReadyLibrary) -> ModelRecord:
        try:
            return rename_model(ctx.engine, model_id, change.filename)
        except ModelNotFound:
            raise HTTPException(404, "Model not found.") from None
        except NameCollision as exc:
            raise HTTPException(409, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except SQLAlchemyError:
            logger.error("Catalog rename failed")
            raise HTTPException(503, "Could not update the catalog.") from None

    def update_deleted_state(ctx: LibraryContext, model_id: int, *, deleted: bool) -> ModelRecord:
        try:
            return set_model_deleted(ctx.engine, model_id, deleted=deleted)
        except ModelNotFound:
            raise HTTPException(404, "Model not found.") from None
        except NameCollision:
            raise HTTPException(409, "Rename or delete the Library model with this filename before restoring.") from None
        except ModelPurgePending:
            raise HTTPException(409, "Permanent deletion is pending. Select the model and retry permanent deletion.") from None
        except SQLAlchemyError:
            logger.error("Catalog deletion state update failed")
            raise HTTPException(503, "Could not update the catalog.") from None

    @app.delete("/api/models/{model_id}")
    def delete(model_id: int, ctx: ReadyLibrary) -> ModelRecord:
        return update_deleted_state(ctx, model_id, deleted=True)

    @app.post("/api/models/purge")
    def purge(request: Request, selection: PurgeRequest, ctx: ReadyLibrary) -> PurgeResult:
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "application/json":
            raise HTTPException(415, "Send the selection as application/json.")
        try:
            return purge_models(ctx.engine, ctx.storage_dir, ctx.thumbnail_cache, selection.ids)
        except ActiveModelSelected:
            raise HTTPException(409, "Only models in Recently deleted can be permanently deleted.") from None
        except SQLAlchemyError:
            logger.error("Could not start permanent deletion.")
            raise HTTPException(503, "Could not update the catalog.") from None

    @app.post("/api/models/{model_id}/restore")
    def restore(model_id: int, ctx: ReadyLibrary) -> ModelRecord:
        return update_deleted_state(ctx, model_id, deleted=False)

    install_backup_routes(app, settings)
    return app
