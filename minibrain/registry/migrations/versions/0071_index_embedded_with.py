import sqlalchemy as sa
from alembic import op

revision = "0071"
down_revision = "0070"


def upgrade() -> None:
    op.add_column("model_indexes", sa.Column("embedded_with", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("model_indexes", "embedded_with")
