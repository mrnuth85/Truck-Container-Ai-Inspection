from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column(
        "repairs",
        sa.Column("currency", sa.String(3), server_default="USD", nullable=False),
    )
    op.add_column("repairs", sa.Column("estimated_cents", sa.BigInteger()))
    op.add_column(
        "repairs",
        sa.Column("priority", sa.String(16), server_default="NORMAL", nullable=False),
    )
    op.add_column("repairs", sa.Column("verified_at", sa.BigInteger()))
    op.create_table(
        "vehicle_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "vehicle",
            sa.ForeignKey("vehicles.id"),
            type_=sa.Integer(),
            index=True,
            nullable=False,
        ),
        sa.Column("driver", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("assigned", sa.BigInteger()),
        sa.Column("ended", sa.BigInteger()),
        sa.Column("actor", sa.Integer(), sa.ForeignKey("users.id")),
    )
    op.create_table(
        "repair_images",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "repair",
            sa.Integer(),
            sa.ForeignKey("repairs.id"),
            index=True,
            nullable=False,
        ),
        sa.Column("owner", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created", sa.BigInteger()),
        sa.Column("mime", sa.String(30)),
        sa.Column("stage", sa.String(20)),
    )
    op.create_table(
        "report_exports",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "inspection", sa.Integer(), sa.ForeignKey("inspections.id"), nullable=False
        ),
        sa.Column("owner", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(20)),
        sa.Column("updated", sa.BigInteger(), index=True),
        sa.Column("created", sa.BigInteger()),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "owner", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, index=True
        ),
        sa.Column(
            "inspection", sa.Integer(), sa.ForeignKey("inspections.id"), nullable=False
        ),
        sa.Column("message", sa.String(180)),
        sa.Column("created", sa.BigInteger()),
        sa.Column("seen", sa.Boolean()),
    )


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback")
