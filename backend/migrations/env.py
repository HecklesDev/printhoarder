from alembic import context
from sqlalchemy import create_engine

from printhoarder.catalog import Base
from printhoarder.config import Settings

settings = Settings.from_environment()


def migrate() -> None:
    if context.is_offline_mode():
        context.configure(url=settings.database_url, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(settings.database_url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


migrate()
