import sqlalchemy as sa
from alembic import op

revision = "0073"
down_revision = "0072"
COLUMNS = ("model_id", "base_model_id", "upstream_route_id")


def upgrade() -> None:
    op.execute(
        "DELETE FROM api_key_scopes WHERE id NOT IN "
        "(SELECT min(id) FROM api_key_scopes GROUP BY key_id, model_id, base_model_id, upstream_route_id)"
    )
    for column in COLUMNS:
        present = sa.text(f"{column} IS NOT NULL")
        op.create_index(
            f"uq_api_key_scopes_{column}",
            "api_key_scopes",
            ["key_id", column],
            unique=True,
            sqlite_where=present,
            postgresql_where=present,
        )


def downgrade() -> None:
    for column in COLUMNS:
        op.drop_index(f"uq_api_key_scopes_{column}", table_name="api_key_scopes")
