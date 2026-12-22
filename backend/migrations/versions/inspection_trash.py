"""Retain inspections until an administrator empties them from Trash."""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"


def upgrade():
    op.add_column("inspections", sa.Column("deleted_at", sa.BigInteger()))
    op.add_column("inspections", sa.Column("deleted_by", sa.Integer()))
    op.create_index("ix_inspections_deleted_at", "inspections", ["deleted_at"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM inspections WHERE deleted_at IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Restore or purge trashed inspections before downgrading")
    op.drop_index("ix_inspections_deleted_at", table_name="inspections")
    op.drop_column("inspections", "deleted_by")
    op.drop_column("inspections", "deleted_at")
