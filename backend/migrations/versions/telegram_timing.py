"""Persist first-upload Telegram timing separately from reanalysis runs."""

from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"


def upgrade():
    op.create_table(
        "telegram_timings",
        sa.Column(
            "photo",
            sa.String(32),
            sa.ForeignKey("photos.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("run", sa.String(32), nullable=False),
        sa.Column("received_ms", sa.BigInteger(), nullable=False),
        sa.Column("image_ms", sa.BigInteger()),
        sa.Column("driver_start_ms", sa.BigInteger()),
        sa.Column("driver_ms", sa.BigInteger()),
    )


def downgrade():
    op.drop_table("telegram_timings")
