from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0053"
down_revision = "0052"

ACTIVE = sa.text("status IN ('queued', 'running', 'paused')")
QUEUED_OR_RUNNING = sa.text("status IN ('queued', 'running')")


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def active_key(where: Any) -> None:
    op.drop_index("uq_jobs_active_key", table_name="jobs")
    op.create_index(
        "uq_jobs_active_key", "jobs", ["idempotency_key"], unique=True, sqlite_where=where, postgresql_where=where
    )


def upgrade() -> None:
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.add_column(sa.Column("pause_requested", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch.add_column(sa.Column("pinned_node", sa.String(), nullable=True))
    active_key(ACTIVE)


def downgrade() -> None:
    active_key(QUEUED_OR_RUNNING)
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.drop_column("pinned_node")
        batch.drop_column("pause_requested")
