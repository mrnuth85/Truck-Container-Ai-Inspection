from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "telegram_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("secret", sa.Text()),
        sa.Column("username", sa.String(64)),
        sa.Column("revision", sa.String(32), nullable=False),
    )


def downgrade():
    op.drop_table("telegram_config")
