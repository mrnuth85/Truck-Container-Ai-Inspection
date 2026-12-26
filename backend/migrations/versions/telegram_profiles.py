"""Retain existing Telegram identities and track profile changes on contact."""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"


def upgrade():
    op.add_column("users", sa.Column("telegram_name", sa.String(300)))
    op.add_column("users", sa.Column("telegram_username", sa.String(64)))
    op.add_column("users", sa.Column("telegram_first_seen", sa.BigInteger()))
    op.add_column("users", sa.Column("telegram_last_seen", sa.BigInteger()))

    # Earlier installations only recorded Telegram contact at upload time.
    op.execute(
        """
        UPDATE users SET
            telegram_first_seen = (SELECT MIN(created) FROM inspections
                WHERE source = 'telegram' AND owner = users.id),
            telegram_last_seen = (SELECT MAX(created) FROM inspections
                WHERE source = 'telegram' AND owner = users.id)
        WHERE telegram IS NOT NULL
    """
    )


def downgrade():
    for field in ("last_seen", "first_seen", "username", "name"):
        op.drop_column("users", "telegram_" + field)
