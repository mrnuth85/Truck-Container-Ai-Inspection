"""Persist pending image retries without keeping a worker occupied."""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"


def upgrade():
    op.create_table(
        "vision_wait",
        sa.Column("photo", sa.String(32), sa.ForeignKey("photos.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("route", sa.String(64), nullable=False),
        sa.Column("due", sa.BigInteger(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("vision_wait")
