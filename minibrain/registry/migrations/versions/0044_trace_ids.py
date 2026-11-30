from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def upgrade() -> None:
    op.add_column("jobs", sa.Column("trace_id", sa.String(), nullable=True))
    op.add_column("request_logs", sa.Column("trace_id", sa.String(), nullable=True))
    op.create_index("ix_request_logs_trace", "request_logs", ["trace_id"])


def downgrade() -> None:
    op.drop_index("ix_request_logs_trace", table_name="request_logs")
    with op.batch_alter_table("request_logs", **keep()) as batch:
        batch.drop_column("trace_id")
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.drop_column("trace_id")
