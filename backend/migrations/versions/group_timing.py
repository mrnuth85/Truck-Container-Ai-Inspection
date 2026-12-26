"""Record Telegram accept times independently of private replies."""

from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"


def upgrade():
    for field in ("forwarded_ms", "flagged_ms"):
        op.add_column("telegram_group_delivery", sa.Column(field, sa.BigInteger()))


def downgrade():
    for field in ("forwarded_ms", "flagged_ms"):
        op.drop_column("telegram_group_delivery", field)
