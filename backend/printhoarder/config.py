from dataclasses import dataclass, field
import os
from pathlib import Path

from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    storage_dir: Path | None = None

    @classmethod
    def from_environment(cls) -> "Settings":
        data_dir = Path(os.environ.get("PRINTHOARDER_DATA_DIR") or PROJECT_ROOT / "data")
        storage_dir = os.environ.get("PRINTHOARDER_STORAGE_DIR")
        return cls(data_dir, Path(storage_dir) if storage_dir else None)

    def __post_init__(self) -> None:
        data_dir = self.data_dir.expanduser().resolve()
        if os.name == "nt" and data_dir.drive.startswith("\\\\"):
            raise ValueError("The SQLite data directory must be on a local filesystem.")
        storage_dir = (self.storage_dir or data_dir / "library").expanduser().resolve()
        object.__setattr__(self, "data_dir", data_dir)
        object.__setattr__(self, "storage_dir", storage_dir)

    @property
    def database_url(self) -> URL:
        return URL.create("sqlite", database=str(self.data_dir / "catalog.sqlite3"))
