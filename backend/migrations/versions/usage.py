from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    for name in ("requests_per_minute", "daily_micro_usd"):
        op.add_column("providers", sa.Column(name, sa.BigInteger()))
    for name in ("input_tokens", "output_tokens", "estimated_micros"):
        op.add_column("attempts", sa.Column(name, sa.BigInteger()))
    op.add_column("attempts", sa.Column("mode", sa.String(20)))
    op.create_index("ix_attempts_created", "attempts", ["created"])
    op.create_index(
        "ix_attempts_provider_model", "attempts", ["provider", "model", "id"]
    )
    op.create_table(
        "finding_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "photo",
            sa.String(32),
            sa.ForeignKey("photos.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("actor", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("before", sa.JSON()),
        sa.Column("after", sa.JSON()),
        sa.Column("created", sa.BigInteger()),
    )


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback")
