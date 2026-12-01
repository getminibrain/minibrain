from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0052"
down_revision = "0051"

TIMESTAMP = sa.DateTime(timezone=True)
COLUMNS = ("restart_requested", "failed_at", "log_artifact_id", "tail", "exit_code", "error", "reason")


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always"}
    return {}


def upgrade() -> None:
    op.add_column("engine_replicas", sa.Column("reason", sa.String(), nullable=True))
    op.add_column("engine_replicas", sa.Column("error", sa.String(), nullable=True))
    op.add_column("engine_replicas", sa.Column("exit_code", sa.Integer(), nullable=True))
    op.add_column("engine_replicas", sa.Column("tail", sa.JSON(), nullable=True))
    op.add_column("engine_replicas", sa.Column("log_artifact_id", sa.String(), nullable=True))
    op.add_column("engine_replicas", sa.Column("failed_at", TIMESTAMP, nullable=True))
    op.add_column(
        "engine_replicas",
        sa.Column("restart_requested", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    with op.batch_alter_table("engine_replicas", **keep()) as batch:
        for column in COLUMNS:
            batch.drop_column(column)
