import sqlalchemy as sa
from alembic import op

revision = "0060"
down_revision = "0059"


def upgrade() -> None:
    with op.batch_alter_table("sources") as batch:
        batch.add_column(sa.Column("json_path", sa.String(), nullable=True))
        batch.add_column(sa.Column("header_name", sa.String(), nullable=True))
        batch.add_column(sa.Column("secret", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sources") as batch:
        batch.drop_column("secret")
        batch.drop_column("header_name")
        batch.drop_column("json_path")
