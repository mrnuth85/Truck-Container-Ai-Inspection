"""Opt-in automatic cleanup for trashed inspections."""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"


def upgrade():
    settings = op.create_table(
        "trash_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.bulk_insert(settings, [{"id": 1, "enabled": False}])


def downgrade():
    op.drop_table("trash_settings")
