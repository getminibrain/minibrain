import sqlalchemy as sa
from alembic import op

revision = "0076"
down_revision = "0075"


def upgrade() -> None:
    op.add_column("deployments", sa.Column("last_request_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("deployments", sa.Column("unloaded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("deployments", sa.Column("unload_reason", sa.String(), nullable=True))
    op.add_column("deployments", sa.Column("load_asked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("engine_replicas", sa.Column("in_flight", sa.Integer(), server_default="0", nullable=False))
    op.create_table(
        "deployment_loads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("base_model_id", sa.String(), nullable=True),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("engine_key", sa.String(), nullable=False),
        sa.Column("pool", sa.String(), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seconds", sa.Double(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["base_model_id"], ["base_models.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_deployment_loads_model", "deployment_loads", ["model", "id"])


def downgrade() -> None:
    op.drop_index("ix_deployment_loads_model", table_name="deployment_loads")
    op.drop_table("deployment_loads")
    op.drop_column("engine_replicas", "in_flight")
    for column in ("load_asked_at", "unload_reason", "unloaded_at", "last_request_at"):
        op.drop_column("deployments", column)
