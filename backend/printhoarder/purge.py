"""Permanently remove selected catalog entries and their managed originals."""

from hashlib import file_digest
import logging
from pathlib import Path
from re import fullmatch
from stat import S_ISREG

from pydantic import BaseModel
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .catalog import CatalogModel
from .model_files import SUPPORTED_FORMATS
from .thumbnails import CACHE_VERSION

logger = logging.getLogger("uvicorn.error")


class ActiveModelSelected(Exception):
    pass


class PurgeFailure(BaseModel):
    id: int
    message: str


class PurgeResult(BaseModel):
    removed: list[int]
    failed: list[PurgeFailure]


def _remove_original(storage_dir: Path, model: CatalogModel) -> None:
    parts = model.storage_path.split("/")
    model_format = model.format.casefold()
    if (
        model_format not in SUPPORTED_FORMATS or len(parts) != 2
        or not fullmatch(r"model-[a-z0-9_]+", parts[0]) or parts[1] != f"original.{model_format}"
    ):
        raise ValueError("The catalog entry does not point to a managed original.")

    directory = storage_dir / parts[0]
    original = directory / parts[1]
    if original.resolve() != original:
        raise ValueError("The stored model path has changed.")
    try:
        metadata = original.lstat()
    except FileNotFoundError:
        # A previous request may have removed the file before committing the catalog change.
        pass
    else:
        if not S_ISREG(metadata.st_mode) or metadata.st_size != model.size_bytes:
            raise ValueError("The stored file does not match the catalog entry.")
        with original.open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != model.sha256:
                raise ValueError("The stored file does not match the catalog entry.")
        original.unlink(missing_ok=True)

    try:
        directory.rmdir()
    except OSError:
        # Keep any unrelated contents in the model directory.
        pass


def _remove_thumbnail(session: Session, cache_dir: Path, model: CatalogModel) -> None:
    if not fullmatch(r"[0-9a-f]{64}", model.sha256):
        return
    other = session.scalar(select(CatalogModel.id).where(
        CatalogModel.sha256 == model.sha256, CatalogModel.id != model.id,
    ).limit(1))
    if other is None:
        path = cache_dir / CACHE_VERSION / f"{model.sha256}.png"
        try:
            if path.resolve() == path:
                path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove cached thumbnail for model %d.", model.id)


def purge_models(engine: Engine, storage_dir: Path, cache_dir: Path, ids: list[int]) -> PurgeResult:
    ids = list(dict.fromkeys(ids))
    with Session(engine) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        selected = list(session.scalars(select(CatalogModel).where(CatalogModel.id.in_(ids))))
        if any(model.deleted_at is None for model in selected):
            raise ActiveModelSelected
        for model in selected:
            model.purge_pending = True
        # Persist the intent before touching storage so restore and retries stay safe after interruption.
        session.commit()

    removed = []
    failed = []
    for model_id in ids:
        try:
            with Session(engine) as session:
                session.execute(text("BEGIN IMMEDIATE"))
                model = session.get(CatalogModel, model_id)
                if model is not None:
                    _remove_original(storage_dir, model)
                    _remove_thumbnail(session, cache_dir, model)
                    session.delete(model)
                session.commit()
            removed.append(model_id)
        except ValueError as exc:
            failed.append(PurgeFailure(id=model_id, message=str(exc)))
        except (OSError, SQLAlchemyError):
            logger.warning("Permanent deletion of model %d needs a retry.", model_id)
            failed.append(PurgeFailure(id=model_id, message="Check catalog and model storage access, then try again."))
    return PurgeResult(removed=removed, failed=failed)
