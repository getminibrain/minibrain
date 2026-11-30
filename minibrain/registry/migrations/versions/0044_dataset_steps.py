import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"

TABLES = ("datasets", "dataset_versions")
COLUMNS = ("steps", "recognisers")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            for name in COLUMNS:
                batch.add_column(sa.Column(name, sa.JSON(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            for name in reversed(COLUMNS):
                batch.drop_column(name)
