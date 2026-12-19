import sqlalchemy as sa
from alembic import op

revision = "0075"
down_revision = "0074"


def upgrade() -> None:
    op.add_column("deployments", sa.Column("gpu_class", sa.String(), nullable=False, server_default="always_on"))
    op.add_column("deployments", sa.Column("memory_gb", sa.Double(), nullable=True))
    op.add_column("deployments", sa.Column("longest_request", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("deployments", "longest_request")
    op.drop_column("deployments", "memory_gb")
    op.drop_column("deployments", "gpu_class")
