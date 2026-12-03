import sqlalchemy as sa
from alembic import op

revision = "0065"
down_revision = "0064"

AUTOINCREMENT = {"sqlite_autoincrement": True}


def upgrade() -> None:
    with op.batch_alter_table("join_requests", table_kwargs=AUTOINCREMENT) as batch:
        batch.drop_column("decided_by")
        batch.drop_column("decided_at")


def downgrade() -> None:
    with op.batch_alter_table("join_requests", table_kwargs=AUTOINCREMENT) as batch:
        batch.add_column(sa.Column("decided_by", sa.String(), nullable=True))
        batch.add_column(sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
