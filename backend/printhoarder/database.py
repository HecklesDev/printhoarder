from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine

from .config import PROJECT_ROOT, Settings


def catalog_engine(settings: Settings) -> Engine:
    # SQLite URI mode prevents reads from creating an empty catalog.
    url = settings.database_url.set(
        database=(settings.data_dir / "catalog.sqlite3").as_uri(),
        query={"mode": "ro", "uri": "true"},
    )
    return create_engine(url)


def check_schema(engine: Engine) -> bool:
    scripts = ScriptDirectory(str(PROJECT_ROOT / "backend" / "migrations"))
    with engine.connect() as connection:
        revisions = MigrationContext.configure(connection).get_current_heads()
    return set(revisions) == set(scripts.get_heads())
