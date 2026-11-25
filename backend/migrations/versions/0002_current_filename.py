"""Track the name shown in the library separately from the original filename."""

from alembic import op
import sqlalchemy as sa

revision = "0002_current_filename"
down_revision = "0001_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("catalog_models", sa.Column("current_filename", sa.String()))


def downgrade() -> None:
    op.drop_column("catalog_models", "current_filename")
