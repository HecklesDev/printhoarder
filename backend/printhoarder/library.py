from datetime import datetime, timezone
from hashlib import sha256
import logging
from os import fsync
from pathlib import Path
from stat import S_ISREG
from typing import NamedTuple

from pydantic import BaseModel, Field
from sqlalchemy import Engine, func, or_, select, text
from sqlalchemy.orm import Session

from .catalog import CatalogModel
from .config import MAX_UPLOAD_MIB, MIB
from .model_files import SUPPORTED_FORMATS, filename_key, model_triangles, validate_filename

logger = logging.getLogger("uvicorn.error")


class NameCollision(Exception):
    pass


class ModelNotFound(Exception):
    pass


class ModelPurgePending(Exception):
    pass


class ModelRecord(BaseModel):
    id: int
    original_filename: str
    current_filename: str
    format: str
    size_bytes: int
    imported_at: datetime
    purge_pending: bool = Field(default=False, exclude_if=lambda pending: not pending)

    @classmethod
    def from_model(cls, model: CatalogModel) -> "ModelRecord":
        return cls(
            id=model.id,
            original_filename=model.original_filename,
            current_filename=model.current_filename or model.original_filename,
            format=model.format,
            size_bytes=model.size_bytes,
            imported_at=model.created_at.replace(tzinfo=timezone.utc),
            purge_pending=model.purge_pending,
        )


class DuplicateModel(Exception):
    def __init__(self, existing: ModelRecord) -> None:
        self.existing = existing


CURRENT_NAME = func.coalesce(CatalogModel.current_filename, CatalogModel.original_filename)
ACTIVE_MODEL = CatalogModel.deleted_at.is_(None)


def list_models(engine: Engine, query: str, *, deleted: bool = False) -> list[ModelRecord]:
    statement = select(CatalogModel)
    if deleted:
        statement = statement.where(~ACTIVE_MODEL).order_by(CatalogModel.deleted_at.desc())
    else:
        statement = statement.where(ACTIVE_MODEL)
    statement = statement.order_by(CatalogModel.id.desc()).limit(100)
    if query:
        key = filename_key(query)
        statement = statement.where(or_(
            func.instr(func.filename_key(CatalogModel.original_filename), key) > 0,
            func.instr(func.filename_key(CURRENT_NAME), key) > 0,
        ))
    with Session(engine) as session:
        return [ModelRecord.from_model(model) for model in session.scalars(statement)]


def _check_name(session: Session, filename: str, model_id: int | None = None) -> None:
    statement = select(CatalogModel.id).where(ACTIVE_MODEL, func.filename_key(CURRENT_NAME) == filename_key(filename))
    if model_id is not None:
        statement = statement.where(CatalogModel.id != model_id)
    if session.scalar(statement.limit(1)) is not None:
        raise NameCollision("A model with that filename already exists.")


def import_model(
    engine: Engine, storage_dir: Path, filename: str, model_format: str, data: bytearray
) -> ModelRecord:
    for _ in model_triangles(data, model_format):
        pass
    digest = sha256(data).hexdigest()
    with Session(engine) as session:
        # Serialize duplicate and name checks with the write across importers.
        session.execute(text("BEGIN IMMEDIATE"))
        existing = session.scalar(
            select(CatalogModel)
            .where(ACTIVE_MODEL, CatalogModel.sha256 == digest)
            .order_by(CatalogModel.id)
            .limit(1)
        )
        if existing is not None:
            raise DuplicateModel(ModelRecord.from_model(existing))
        _check_name(session, filename)
        # The storage name survives rollback. Only reuse an uncataloged copy
        # after comparing its complete contents with the incoming file prefix.
        slot = 0
        while True:
            directory = storage_dir / f"model-{digest}_{slot}"
            original = directory / f"original.{model_format}"
            slot += 1
            if session.scalar(select(CatalogModel.id).where(
                CatalogModel.storage_path == original.relative_to(storage_dir).as_posix()
            ).limit(1)) is not None:
                continue
            try:
                directory.mkdir(mode=0o700)
                fresh = True
                break
            except FileExistsError:
                if directory.resolve() != directory or not directory.is_dir():
                    continue
                contents = list(directory.iterdir())
                if not contents or contents == [original] and S_ISREG(original.lstat().st_mode):
                    fresh = False
                    break
        created = False
        try:
            if not fresh and original.exists():
                with original.open("r+b") as output:
                    offset = 0
                    while chunk := output.read(MIB):
                        if chunk != memoryview(data)[offset:offset + len(chunk)]:
                            raise OSError("The incomplete import does not match the retry.")
                        offset += len(chunk)
                    output.write(memoryview(data)[offset:])
                    output.flush()
                    fsync(output.fileno())
            else:
                with original.open("xb") as output:
                    created = True
                    output.write(data)
                    output.flush()
                    fsync(output.fileno())
            model = CatalogModel(
                original_filename=filename,
                storage_path=original.relative_to(storage_dir).as_posix(),
                sha256=digest,
                format=model_format,
                size_bytes=len(data),
            )
            session.add(model)
            session.flush()
            record = ModelRecord.from_model(model)
        except Exception:
            try:
                if created:
                    original.unlink()
                if fresh:
                    directory.rmdir()
            except OSError:
                logger.error("Could not clean up an incomplete model import.")
            raise
        # Keep the bytes if a commit fails and its outcome cannot be confirmed.
        session.commit()
        return record


def rename_model(engine: Engine, model_id: int, filename: str) -> ModelRecord:
    with Session(engine) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        model = session.get(CatalogModel, model_id)
        if model is None or model.deleted_at is not None:
            raise ModelNotFound
        model_format = model.format.casefold()
        if model_format not in SUPPORTED_FORMATS:
            raise ValueError("Only STL, 3MF, and OBJ catalog entries can be renamed.")
        validate_filename(filename, expected_format=model_format)
        _check_name(session, filename, model.id)
        model.current_filename = filename
        record = ModelRecord.from_model(model)
        session.commit()
        return record


def set_model_deleted(engine: Engine, model_id: int, *, deleted: bool) -> ModelRecord:
    with Session(engine) as session:
        # Restore shares the import and rename lock so a filename can only be claimed once.
        session.execute(text("BEGIN IMMEDIATE"))
        model = session.get(CatalogModel, model_id)
        if model is None:
            raise ModelNotFound
        record = ModelRecord.from_model(model)
        if deleted and model.deleted_at is None:
            model.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        elif not deleted and model.deleted_at is not None:
            if model.purge_pending:
                raise ModelPurgePending
            _check_name(session, record.current_filename)
            model.deleted_at = None
        session.commit()
        return record


class VerifiedModel(NamedTuple):
    format: str
    filename: str
    data: bytes


def read_verified_model(engine: Engine, storage_dir: Path, model_id: int) -> VerifiedModel:
    with Session(engine) as session:
        model = session.get(CatalogModel, model_id)
    if model is None or model.deleted_at is not None:
        raise ModelNotFound
    model_format = model.format.casefold()
    if model_format not in SUPPORTED_FORMATS:
        raise ValueError("Previews are available for STL, 3MF, and OBJ files.")

    relative = model.storage_path
    if (
        any(part in ("", ".", "..") for part in relative.split("/"))
        or any(char in relative for char in ("\\", ":", "\0"))
    ):
        raise FileNotFoundError

    stored = (storage_dir / relative).resolve(strict=True)
    if not stored.is_relative_to(storage_dir) or not stored.is_file():
        raise FileNotFoundError

    if model.size_bytes > MAX_UPLOAD_MIB * MIB:
        raise ValueError("The stored model exceeds the preview size limit.")
    if model.size_bytes <= 0:
        raise ValueError("The stored model does not match the catalog entry.")
    with stored.open("rb") as source:
        data = source.read(model.size_bytes + 1)
    if len(data) != model.size_bytes or sha256(data).hexdigest() != model.sha256:
        raise ValueError("The stored model does not match the catalog entry.")
    return VerifiedModel(model_format, model.current_filename or model.original_filename, data)
