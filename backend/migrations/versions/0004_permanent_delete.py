"""Track interrupted permanent deletions and prevent catalog ID reuse."""

from alembic import op
import sqlalchemy as sa

revision = "0004_permanent_delete"
down_revision = "0003_deleted_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("BEGIN IMMEDIATE")
    ddl = op.get_bind().exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'catalog_models'"
    ).scalar_one()
    if "AUTOINCREMENT" in ddl.upper():
        # A prior downgrade preserves the sequence so stale requests cannot match a new ID.
        op.add_column("catalog_models", sa.Column("purge_pending", sa.Boolean(), server_default=sa.false(), nullable=False))
        return
    with op.batch_alter_table(
        "catalog_models", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch:
        batch.add_column(sa.Column("purge_pending", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.execute("BEGIN IMMEDIATE")
    pending = op.get_bind().exec_driver_sql("SELECT 1 FROM catalog_models WHERE purge_pending LIMIT 1").scalar()
    if pending:
        raise RuntimeError("Finish pending permanent deletions before removing their catalog state.")
    op.drop_column("catalog_models", "purge_pending")
