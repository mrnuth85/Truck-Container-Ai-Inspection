"""Distinguish web additions from the original Telegram upload."""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"


def upgrade():
    op.add_column("photos", sa.Column("source", sa.String(15)))
    op.execute(
        """
        UPDATE photos SET source = (
            SELECT source FROM inspections WHERE inspections.id = photos.inspection
        )
    """
    )


def downgrade():
    op.drop_column("photos", "source")
