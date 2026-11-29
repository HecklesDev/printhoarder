"""Keep deleted catalog entries available for restoration."""

from alembic import op
import sqlalchemy as sa

revision = "0003_deleted_at"
down_revision = "0002_current_filename"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("catalog_models", sa.Column("deleted_at", sa.DateTime()))


def downgrade() -> None:
    op.drop_column("catalog_models", "deleted_at")
