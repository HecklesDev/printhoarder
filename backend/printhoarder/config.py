from dataclasses import dataclass, field
import os
from pathlib import Path

from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIB = 1024 * 1024
DEFAULT_UPLOAD_MIB = 50
MAX_UPLOAD_MIB = 500
UPLOAD_SETTING_ERROR = f"PRINTHOARDER_MAX_UPLOAD_MIB must be an integer from 1 to {MAX_UPLOAD_MIB}."


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")
    storage_dir: Path | None = None
    max_upload_mib: int = DEFAULT_UPLOAD_MIB

    @classmethod
    def from_environment(cls) -> "Settings":
        data_dir = Path(os.environ.get("PRINTHOARDER_DATA_DIR") or PROJECT_ROOT / "data")
        storage_dir = os.environ.get("PRINTHOARDER_STORAGE_DIR")
        try:
            max_upload_mib = int(os.environ.get("PRINTHOARDER_MAX_UPLOAD_MIB") or str(DEFAULT_UPLOAD_MIB))
        except ValueError:
            raise ValueError(UPLOAD_SETTING_ERROR) from None
        return cls(data_dir, Path(storage_dir) if storage_dir else None, max_upload_mib)

    def __post_init__(self) -> None:
        if not isinstance(self.max_upload_mib, int) or not 1 <= self.max_upload_mib <= MAX_UPLOAD_MIB:
            raise ValueError(UPLOAD_SETTING_ERROR)
        data_dir = self.data_dir.expanduser().resolve()
        if os.name == "nt" and data_dir.drive.startswith("\\\\"):
            raise ValueError("The SQLite data directory must be on a local filesystem.")
        storage_dir = (self.storage_dir or data_dir / "library").expanduser().resolve()
        object.__setattr__(self, "data_dir", data_dir)
        object.__setattr__(self, "storage_dir", storage_dir)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mib * MIB

    @property
    def database_url(self) -> URL:
        return URL.create("sqlite", database=str(self.data_dir / "catalog.sqlite3"))
