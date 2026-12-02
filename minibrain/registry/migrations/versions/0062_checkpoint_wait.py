from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0062"
down_revision = "0061"


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def upgrade() -> None:
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.add_column(sa.Column("pinned_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.drop_column("pinned_until")
