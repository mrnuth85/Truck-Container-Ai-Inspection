"""Keep reply context and delivery state per Telegram photo."""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"


def upgrade():
    op.add_column("photos", sa.Column("telegram_message_id", sa.BigInteger()))
    op.add_column("photos", sa.Column("telegram_language", sa.String(2)))
    op.add_column("photos", sa.Column("telegram_sent_run", sa.String(32)))


def downgrade():
    for field in ("sent_run", "language", "message_id"):
        op.drop_column("photos", "telegram_" + field)
