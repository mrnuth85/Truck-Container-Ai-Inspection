"""Temporary bot acknowledgements, one per upload or album."""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"


def upgrade():
    op.create_table(
        "telegram_confirmations",
        sa.Column(
            "inspection",
            sa.Integer(),
            sa.ForeignKey("inspections.id"),
            primary_key=True,
        ),
        sa.Column("bot_id", sa.BigInteger(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("created", sa.BigInteger(), nullable=False),
        sa.Column("delivered", sa.Boolean(), nullable=False),
    )


def downgrade():
    op.drop_table("telegram_confirmations")
