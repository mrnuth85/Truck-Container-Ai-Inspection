"""Group forwarding is opt-in. No historical photos are queued."""

from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"


def upgrade():
    op.create_table(
        "telegram_group",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat", sa.BigInteger(), nullable=False),
        sa.Column("bot", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("alerts", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
    )
    op.create_table(
        "telegram_group_delivery",
        sa.Column(
            "photo",
            sa.String(32),
            sa.ForeignKey("photos.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.String(32), nullable=False, index=True),
        sa.Column("sender", sa.BigInteger(), nullable=False),
        sa.Column("forwarded", sa.BigInteger()),
        sa.Column("flagged", sa.BigInteger()),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("due", sa.BigInteger(), index=True),
        sa.Column("error", sa.String(80)),
    )


def downgrade():
    op.drop_table("telegram_group_delivery")
    op.drop_table("telegram_group")
