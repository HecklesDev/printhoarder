from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Index, Integer, String, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CatalogModel(Base):
    __tablename__ = "catalog_models"
    __table_args__ = (Index("ix_catalog_models_sha256", "sha256"), {"sqlite_autoincrement": True})

    id: Mapped[int] = mapped_column(primary_key=True)
    original_filename: Mapped[str] = mapped_column(String)
    current_filename: Mapped[str | None] = mapped_column(String)
    storage_path: Mapped[str] = mapped_column(String, unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    format: Mapped[str] = mapped_column(String)
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    purge_pending: Mapped[bool] = mapped_column(Boolean, server_default=false())
