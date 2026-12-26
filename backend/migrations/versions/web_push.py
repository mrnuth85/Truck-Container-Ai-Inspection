"""Encrypted browser subscriptions and transactional delivery queue."""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"


def upgrade():
    op.create_table(
        "push_key",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("secret", sa.Text, nullable=False),
    )
    op.create_table(
        "push_devices",
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("endpoint", sa.String(64), unique=True, nullable=False),
        sa.Column("secret", sa.Text, nullable=False),
        sa.Column("sound", sa.Boolean, nullable=False),
    )
    op.create_table(
        "push_deliveries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "session_id",
            sa.String(64),
            sa.ForeignKey("push_devices.session_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "inspection", sa.Integer, sa.ForeignKey("inspections.id"), nullable=False
        ),
        sa.Column("created", sa.BigInteger, nullable=False),
        sa.Column("due", sa.BigInteger, nullable=False, index=True),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.UniqueConstraint("session_id", "inspection"),
    )


def downgrade():
    op.drop_table("push_deliveries")
    op.drop_table("push_devices")
    op.drop_table("push_key")
