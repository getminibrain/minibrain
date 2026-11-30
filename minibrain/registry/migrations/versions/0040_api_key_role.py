from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def upgrade() -> None:
    op.add_column("api_keys", sa.Column("role", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("api_keys", **keep()) as batch:
        batch.drop_column("role")
