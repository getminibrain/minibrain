import sqlalchemy as sa
from alembic import op

revision = "0070"
down_revision = "0069"


def upgrade() -> None:
    op.add_column("nodes", sa.Column("address", sa.String(), nullable=True))
    op.add_column("gateways", sa.Column("address", sa.String(), nullable=True))
    op.add_column("gateways", sa.Column("zone", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("gateways", "zone")
    op.drop_column("gateways", "address")
    op.drop_column("nodes", "address")
