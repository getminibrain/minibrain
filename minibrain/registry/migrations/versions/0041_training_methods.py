import sqlalchemy as sa
from alembic import op

revision = "0041"
down_revision = "0040"

BACKFILL = "UPDATE versions SET method = 'sft' WHERE kind = 'lora'"


def upgrade() -> None:
    with op.batch_alter_table("versions") as batch:
        batch.add_column(sa.Column("method", sa.String(), nullable=True))
    op.execute(BACKFILL)


def downgrade() -> None:
    with op.batch_alter_table("versions") as batch:
        batch.drop_column("method")
