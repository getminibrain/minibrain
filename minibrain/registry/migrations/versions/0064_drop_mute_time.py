import sqlalchemy as sa
from alembic import op

revision = "0064"
down_revision = "0063"


def upgrade() -> None:
    with op.batch_alter_table("notification_mutes") as batch:
        batch.drop_column("muted_at")


def downgrade() -> None:
    with op.batch_alter_table("notification_mutes") as batch:
        batch.add_column(sa.Column("muted_at", sa.DateTime(timezone=True), nullable=True))
