from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event

from .config import PROJECT_ROOT, Settings
from .model_files import filename_key


def catalog_engine(settings: Settings) -> Engine:
    # Open an existing database only. Alembic creates and migrates the catalog.
    url = settings.database_url.set(
        database=(settings.data_dir / "catalog.sqlite3").as_uri(),
        query={"mode": "rw", "uri": "true"},
    )
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def register_filename_key(connection, _) -> None:
        connection.create_function("filename_key", 1, filename_key, deterministic=True)

    return engine


def check_schema(engine: Engine) -> bool:
    scripts = ScriptDirectory(str(PROJECT_ROOT / "backend" / "migrations"))
    with engine.connect() as connection:
        revisions = MigrationContext.configure(connection).get_current_heads()
    return set(revisions) == set(scripts.get_heads())
