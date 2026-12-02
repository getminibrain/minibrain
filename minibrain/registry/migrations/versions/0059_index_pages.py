import sqlalchemy as sa
from alembic import op

revision = "0059"
down_revision = "0058"


def upgrade() -> None:
    with op.batch_alter_table("index_documents") as batch:
        batch.add_column(sa.Column("pages", sa.Integer(), nullable=True))
    with op.batch_alter_table("index_chunks") as batch:
        batch.add_column(sa.Column("page", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("index_chunks") as batch:
        batch.drop_column("page")
    with op.batch_alter_table("index_documents") as batch:
        batch.drop_column("pages")
