from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import __version__
from .catalog import CatalogModel
from .config import Settings
from .database import catalog_engine, check_schema

logger = logging.getLogger("uvicorn.error")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    engine = catalog_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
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

    def catalog_ready() -> bool:
        try:
            return check_schema(engine)
        except SQLAlchemyError:
            return False

    @app.get("/api/health")
    def health(response: Response) -> dict[str, str]:
        response.headers["Cache-Control"] = "no-store"
        if not catalog_ready():
            response.status_code = 503
            return {"status": "degraded", "version": __version__}
        return {"status": "ok", "version": __version__}

    @app.get("/api/version")
    def version() -> dict[str, str]:
        return {"name": "PrintHoarder", "version": __version__}

    @app.get("/api/models")
    def models() -> list[dict[str, int | str]]:
        if not catalog_ready():
            raise HTTPException(503, "Catalog unavailable. Check the database and migrations.")
        try:
            with Session(engine) as session:
                statement = select(CatalogModel).order_by(CatalogModel.id.desc()).limit(100)
                return [
                    {
                        "id": model.id,
                        "original_filename": model.original_filename,
                        "format": model.format,
                        "size_bytes": model.size_bytes,
                    }
                    for model in session.scalars(statement)
                ]
        except SQLAlchemyError:
            logger.error("Catalog query failed")
            raise HTTPException(503, "Catalog unavailable.") from None

    return app
