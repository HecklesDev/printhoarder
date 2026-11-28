from hashlib import sha256
import logging
from os import fsync
from pathlib import Path
from tempfile import mkdtemp

from pydantic import BaseModel
from sqlalchemy import Engine, func, or_, select, text
from sqlalchemy.orm import Session

from .catalog import CatalogModel
from .stl import MAX_UPLOAD_BYTES, filename_key, validate_filename, validate_stl

logger = logging.getLogger("uvicorn.error")


class NameCollision(Exception):
    pass


class ModelNotFound(Exception):
    pass


class ModelRecord(BaseModel):
    id: int
    original_filename: str
    current_filename: str
    format: str
    size_bytes: int

    @classmethod
    def from_model(cls, model: CatalogModel) -> "ModelRecord":
        return cls(
            id=model.id,
            original_filename=model.original_filename,
            current_filename=model.current_filename or model.original_filename,
            format=model.format,
            size_bytes=model.size_bytes,
        )


class DuplicateStl(Exception):
    def __init__(self, existing: ModelRecord) -> None:
        super().__init__("This STL is already in your library.")
        self.existing = existing


CURRENT_NAME = func.coalesce(CatalogModel.current_filename, CatalogModel.original_filename)


def list_models(engine: Engine, query: str) -> list[ModelRecord]:
    statement = select(CatalogModel).order_by(CatalogModel.id.desc()).limit(100)
    if query:
        key = filename_key(query)
        statement = statement.where(or_(
            func.instr(func.filename_key(CatalogModel.original_filename), key) > 0,
            func.instr(func.filename_key(CURRENT_NAME), key) > 0,
        ))
    with Session(engine) as session:
        return [ModelRecord.from_model(model) for model in session.scalars(statement)]


def _check_name(session: Session, filename: str, model_id: int | None = None) -> None:
    statement = select(CatalogModel.id).where(func.filename_key(CURRENT_NAME) == filename_key(filename))
    if model_id is not None:
        statement = statement.where(CatalogModel.id != model_id)
    if session.scalar(statement.limit(1)) is not None:
        raise NameCollision("A model with that filename already exists.")


def import_model(engine: Engine, storage_dir: Path, filename: str, data: bytearray) -> ModelRecord:
    validate_stl(data)
    digest = sha256(data).hexdigest()
    with Session(engine) as session:
        # Serialize duplicate and name checks with the write across importers.
        session.execute(text("BEGIN IMMEDIATE"))
        existing = session.scalar(
            select(CatalogModel)
            .where(CatalogModel.sha256 == digest)
            .order_by(CatalogModel.id)
            .limit(1)
        )
        if existing is not None:
            raise DuplicateStl(ModelRecord.from_model(existing))
        _check_name(session, filename)
        directory = Path(mkdtemp(prefix="model-", dir=storage_dir))
        original = directory / "original.stl"
        created = False
        try:
            with original.open("xb") as output:
                created = True
                output.write(data)
                output.flush()
                fsync(output.fileno())
            model = CatalogModel(
                original_filename=filename,
                storage_path=original.relative_to(storage_dir).as_posix(),
                sha256=digest,
                format="stl",
                size_bytes=len(data),
            )
            session.add(model)
            session.flush()
            record = ModelRecord.from_model(model)
        except Exception:
            try:
                if created:
                    original.unlink()
                directory.rmdir()
            except OSError:
                logger.error("Could not clean up an incomplete STL import.")
            raise
        # Keep the bytes if a commit fails and its outcome cannot be confirmed.
        session.commit()
        return record


def rename_model(engine: Engine, model_id: int, filename: str) -> ModelRecord:
    validate_filename(filename)
    with Session(engine) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        model = session.get(CatalogModel, model_id)
        if model is None:
            raise ModelNotFound
        if model.format.casefold() != "stl":
            raise ValueError("Only STL catalog entries can be renamed.")
        _check_name(session, filename, model.id)
        model.current_filename = filename
        record = ModelRecord.from_model(model)
        session.commit()
        return record


def read_verified_stl(engine: Engine, storage_dir: Path, model_id: int) -> bytes:
    with Session(engine) as session:
        model = session.get(CatalogModel, model_id)
    if model is None:
        raise ModelNotFound
    if model.format.casefold() != "stl":
        raise ValueError("Previews are available for STL files.")

    relative = model.storage_path
    if (
        any(part in ("", ".", "..") for part in relative.split("/"))
        or any(char in relative for char in ("\\", ":", "\0"))
    ):
        raise FileNotFoundError

    stored = (storage_dir / relative).resolve(strict=True)
    if not stored.is_relative_to(storage_dir) or not stored.is_file():
        raise FileNotFoundError

    with stored.open("rb") as source:
        data = source.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("The stored STL exceeds the preview size limit.")
    if len(data) != model.size_bytes or sha256(data).hexdigest() != model.sha256:
        raise ValueError("The stored STL does not match the catalog entry.")
    return data
