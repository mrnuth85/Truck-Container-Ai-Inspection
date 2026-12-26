from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "submissions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column(
            "inspection", sa.Integer(), sa.ForeignKey("inspections.id"), nullable=False
        ),
    )
    op.create_table(
        "password_resets",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("owner", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires", sa.BigInteger(), nullable=False),
    )


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback")
