"""Per-result Telegram feedback and admin controls."""

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"


def upgrade():
    op.create_table(
        "telegram_action_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("buttons", sa.JSON(), nullable=False),
    )
    op.create_table(
        "telegram_replies",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "photo",
            sa.String(32),
            sa.ForeignKey("photos.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("run", sa.String(32), nullable=False),
        sa.Column("buttons", sa.JSON(), nullable=False),
        sa.Column("rating", sa.String(4)),
        sa.Column("retried", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("photo", "run"),
    )


def downgrade():
    op.drop_table("telegram_replies")
    op.drop_table("telegram_action_settings")
