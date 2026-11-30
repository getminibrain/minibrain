from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0049"
down_revision = "0048"

TIMESTAMP = sa.DateTime(timezone=True)
SCOPE_ROUTE = "fk_api_key_scopes_upstream_route"
LOG_ROUTE = "fk_request_logs_upstream_route"
LOG_INDEX = "ix_request_logs_route"


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def upgrade() -> None:
    op.create_table(
        "upstream_routes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("reference_model_id", sa.Integer(), nullable=True),
        sa.Column("request_bodies", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=True),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.Column("updated_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["reference_model_id"], ["reference_models.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "labelling_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.Column("reference_model_id", sa.Integer(), nullable=True),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("provider_model", sa.String(), nullable=False),
        sa.Column("base_url", sa.String(), nullable=False),
        sa.Column("input_price", sa.Double(), nullable=False),
        sa.Column("output_price", sa.Double(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("dataset", sa.String(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("samples", sa.Integer(), nullable=False),
        sa.Column("estimate", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("usage", sa.JSON(), nullable=True),
        sa.Column("outcome", sa.JSON(), nullable=True),
        sa.Column("requested_by", sa.String(), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.Column("finished_at", TIMESTAMP, nullable=True),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reference_model_id"], ["reference_models.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_labelling_runs_model", "labelling_runs", ["model_id", "id"])
    with op.batch_alter_table("api_key_scopes", **keep()) as batch:
        batch.add_column(sa.Column("upstream_route_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(SCOPE_ROUTE, "upstream_routes", ["upstream_route_id"], ["id"], ondelete="CASCADE")
    with op.batch_alter_table("request_logs", **keep()) as batch:
        batch.add_column(sa.Column("upstream_route_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(LOG_ROUTE, "upstream_routes", ["upstream_route_id"], ["id"], ondelete="SET NULL")
    op.create_index(LOG_INDEX, "request_logs", ["upstream_route_id", "id"])
    with op.batch_alter_table("sources", **keep()) as batch:
        batch.add_column(sa.Column("origin", sa.JSON(), nullable=True))
    with op.batch_alter_table("feedback", **keep()) as batch:
        batch.add_column(sa.Column("agreement", sa.Double(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("feedback", **keep()) as batch:
        batch.drop_column("agreement")
    with op.batch_alter_table("sources", **keep()) as batch:
        batch.drop_column("origin")
    op.drop_index(LOG_INDEX, table_name="request_logs")
    with op.batch_alter_table("request_logs", **keep()) as batch:
        batch.drop_constraint(LOG_ROUTE, type_="foreignkey")
        batch.drop_column("upstream_route_id")
    with op.batch_alter_table("api_key_scopes", **keep()) as batch:
        batch.drop_constraint(SCOPE_ROUTE, type_="foreignkey")
        batch.drop_column("upstream_route_id")
    op.drop_index("ix_labelling_runs_model", table_name="labelling_runs")
    op.drop_table("labelling_runs")
    op.drop_table("upstream_routes")
