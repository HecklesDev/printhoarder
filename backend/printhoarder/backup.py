"""Create, verify, and restore a local PrintHoarder library snapshot."""

from argparse import ArgumentParser
from collections.abc import Iterator
from contextlib import closing, contextmanager, nullcontext
from hashlib import file_digest, sha256
import json
from os import fsync
from pathlib import Path
from re import fullmatch
from shutil import rmtree
import sqlite3
import sys
from unicodedata import normalize

from alembic.script import ScriptDirectory

from .config import MAX_UPLOAD_MIB, MIB, PROJECT_ROOT, Settings
from .model_files import RESERVED_NAMES

MANIFEST = "backup.json"
CATALOG = "catalog.sqlite3"
MODELS = "library"
FORMAT_VERSION = 1
CHUNK_SIZE = 1024 * 1024


@contextmanager
def _new_directory(destination: Path) -> Iterator[Path]:
    destination = destination.expanduser().absolute()
    parent = destination.parent.resolve(strict=True)
    target = parent / destination.name
    target.mkdir()
    try:
        yield target
    except BaseException:
        if target.resolve() == target and target.parent == parent:
            rmtree(target)
        raise


def _catalog_connection(path: Path, mode: str = "ro", *, immutable: bool = False) -> sqlite3.Connection:
    uri = path.as_uri() + f"?mode={mode}" + ("&immutable=1" if immutable else "")
    connection = sqlite3.connect(uri, uri=True, timeout=30)
    connection.execute("PRAGMA trusted_schema = OFF")
    return connection


def _checked_catalog(path: Path) -> list[tuple[int, str, str, int, int]]:
    with closing(_catalog_connection(path, immutable=True)) as catalog:
        if catalog.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("The catalog failed SQLite's integrity check.")
        if catalog.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('trigger', 'view') LIMIT 1").fetchone():
            raise ValueError("The catalog contains unexpected views or triggers.")
        revisions = {row[0] for row in catalog.execute("SELECT version_num FROM alembic_version")}
        migrations = ScriptDirectory(str(PROJECT_ROOT / "backend" / "migrations"))
        if revisions != set(migrations.get_heads()):
            raise ValueError("The catalog revision does not match this PrintHoarder version.")
        return catalog.execute(
            "SELECT id, storage_path, sha256, size_bytes, purge_pending FROM catalog_models ORDER BY id"
        ).fetchall()


def _model_paths(relative: str, root: Path, seen: set[str]) -> Path:
    parts = relative.split("/")
    if any(
        part in ("", ".", "..") or part != part.rstrip(" .")
        or any(char in '<>:"\\|?*' or ord(char) < 32 or ord(char) == 127 for char in part)
        or part.split(".", 1)[0].rstrip().casefold() in RESERVED_NAMES
        for part in parts
    ):
        raise ValueError("The catalog contains an unsafe model path.")
    key = normalize("NFC", relative).casefold()
    if key in seen:
        raise ValueError("The catalog contains model paths that collide on some filesystems.")
    seen.add(key)
    source = root.joinpath(*parts)
    if source.resolve() != source:
        raise ValueError("A model path points to a link.")
    return source


def _check_files(catalog: Path, source: Path, destination: Path | None = None) -> tuple[int, int]:
    if source.resolve() != source or not source.is_dir():
        raise ValueError("The model storage directory is missing or linked.")
    if destination is not None:
        destination.mkdir()
    rows = _checked_catalog(catalog)
    paths: set[str] = set()
    copied = 0
    for model_id, relative, expected_hash, size, pending in rows:
        if (
            not isinstance(relative, str) or not isinstance(size, int) or not 0 < size <= MAX_UPLOAD_MIB * MIB
            or not isinstance(expected_hash, str) or not fullmatch(r"[0-9a-f]{64}", expected_hash)
            or pending not in (0, 1)
        ):
            raise ValueError(f"Catalog model {model_id} has invalid storage metadata.")
        original = _model_paths(relative, source, paths)
        if pending and not original.exists():
            # A purge can remove the file before deleting its catalog record.
            continue
        if not original.is_file() or original.stat().st_size != size:
            raise ValueError(f"Stored file for model {model_id} is missing or has changed size.")
        target = destination.joinpath(*original.relative_to(source).parts) if destination is not None else None
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
        digest, copied_bytes = sha256(), 0
        output = target.open("xb") if target is not None else nullcontext()
        with output as result, original.open("rb") as data:
            while chunk := data.read(CHUNK_SIZE):
                copied_bytes += len(chunk)
                if copied_bytes > size:
                    raise ValueError(f"Stored file for model {model_id} changed while reading it.")
                digest.update(chunk)
                if result is not None:
                    result.write(chunk)
            if copied_bytes != size or digest.hexdigest() != expected_hash:
                raise ValueError(f"Stored file for model {model_id} does not match its catalog hash.")
            if result is not None:
                result.flush()
                fsync(result.fileno())
        copied += 1
    return len(rows), copied


def _file_hash(path: Path) -> str:
    if path.resolve() != path or not path.is_file():
        raise ValueError("The backup catalog is missing or linked.")
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def _manifest(source: Path) -> dict:
    manifest = source / MANIFEST
    if manifest.resolve() != manifest or not manifest.is_file():
        raise ValueError("The backup is incomplete or its manifest is linked.")
    with manifest.open("rb") as file:
        raw = file.read(4097)
    if len(raw) > 4096:
        raise ValueError("The backup manifest is too large.")
    info = json.loads(raw)
    if not isinstance(info, dict) or info.get("format_version") != FORMAT_VERSION:
        raise ValueError("The backup format is unsupported.")
    if _file_hash(source / CATALOG) != info.get("catalog_sha256"):
        raise ValueError("The backup catalog does not match its manifest hash.")
    return info


def _check_counts(info: dict, counts: tuple[int, int]) -> None:
    if (info.get("catalog_entries"), info.get("model_files")) != counts:
        raise ValueError("The backup file and catalog counts do not match its manifest.")


def create_backup(settings: Settings, destination: Path) -> tuple[int, int]:
    storage = settings.storage_dir
    assert storage is not None
    if destination.expanduser().resolve().is_relative_to(storage):
        raise ValueError("Choose a backup destination outside managed model storage.")
    catalog = settings.data_dir / CATALOG
    with _new_directory(destination) as target:
        with closing(_catalog_connection(catalog, "rw")) as guard:
            # Catalog writes and permanent deletion share this lock with the snapshot.
            guard.execute("BEGIN IMMEDIATE")
            with closing(_catalog_connection(catalog)) as live, closing(sqlite3.connect(target / CATALOG)) as snapshot:
                live.backup(snapshot)
            counts = _check_files(target / CATALOG, storage, target / MODELS)
        info = {
            "format_version": FORMAT_VERSION,
            "catalog_sha256": _file_hash(target / CATALOG),
            "catalog_entries": counts[0],
            "model_files": counts[1],
        }
        with (target / MANIFEST).open("x", encoding="utf-8") as output:
            json.dump(info, output, indent=2)
            output.write("\n")
            output.flush()
            fsync(output.fileno())
    return counts


def verify_backup(backup: Path) -> tuple[int, int]:
    source = backup.expanduser().resolve(strict=True)
    info = _manifest(source)
    counts = _check_files(source / CATALOG, source / MODELS)
    _check_counts(info, counts)
    return counts


def restore_backup(backup: Path, destination: Path) -> tuple[int, int]:
    source = backup.expanduser().resolve(strict=True)
    if destination.expanduser().resolve().is_relative_to(source):
        raise ValueError("Choose a restore destination outside the backup directory.")
    info = _manifest(source)
    with _new_directory(destination) as target:
        with (source / CATALOG).open("rb") as input_file, (target / CATALOG).open("xb") as output:
            while chunk := input_file.read(CHUNK_SIZE):
                output.write(chunk)
            output.flush()
            fsync(output.fileno())
        if _file_hash(target / CATALOG) != info["catalog_sha256"]:
            raise ValueError("The restored catalog does not match the backup hash.")
        counts = _check_files(target / CATALOG, source / MODELS, target / MODELS)
        _check_counts(info, counts)
    return counts


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="Back up the configured library into a new directory.")
    create.add_argument("destination", type=Path)
    verify = commands.add_parser("verify", help="Check the catalog and stored files in a backup.")
    verify.add_argument("backup", type=Path)
    restore = commands.add_parser("restore", help="Restore a backup into a new library directory.")
    restore.add_argument("backup", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "create":
            entries, files = create_backup(Settings.from_environment(), args.destination)
        elif args.command == "verify":
            entries, files = verify_backup(args.backup)
        else:
            entries, files = restore_backup(args.backup, args.destination)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"PrintHoarder {args.command} failed: {error}", file=sys.stderr)
        return 1
    print(f"{args.command.capitalize()} complete. {entries} catalog entries and {files} verified model files.")
    if args.command == "restore":
        print(f"Catalog directory: {args.destination.resolve()}")
        print(f"Model storage directory: {args.destination.resolve() / MODELS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
