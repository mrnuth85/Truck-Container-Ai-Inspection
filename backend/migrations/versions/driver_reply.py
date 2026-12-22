"""Checkpoint driver instructions separately from the annotated media."""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"


def upgrade():
    op.add_column("photos", sa.Column("telegram_driver_run", sa.String(32)))


def downgrade():
    op.drop_column("photos", "telegram_driver_run")
