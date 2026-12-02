import sqlalchemy as sa
from alembic import op

revision = "0058"
down_revision = "0057"

RUN_TABLES = ("reference_runs", "labelling_runs")


def upgrade() -> None:
    op.add_column("reference_models", sa.Column("region", sa.String(), nullable=True))
    op.add_column("reference_models", sa.Column("auth", sa.String(), server_default="api_key", nullable=False))
    for table in ("reference_models", *RUN_TABLES):
        op.add_column(table, sa.Column("inside_network", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    for table in ("reference_models", *RUN_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("inside_network")
    with op.batch_alter_table("reference_models") as batch:
        batch.drop_column("auth")
        batch.drop_column("region")
