"""An explicitly remembered session has no server-side deadline."""

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"


def upgrade():
    with op.batch_alter_table("sessions") as batch:
        batch.alter_column("expires", existing_type=sa.BigInteger(), nullable=True)


def downgrade():
    # A downgrade cannot retain sessions without a deadline.
    op.execute("DELETE FROM sessions WHERE expires IS NULL")
    with op.batch_alter_table("sessions") as batch:
        batch.alter_column("expires", existing_type=sa.BigInteger(), nullable=False)
