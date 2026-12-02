from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"

TIMESTAMP = sa.DateTime(timezone=True)
AUTOINCREMENT = {"sqlite_autoincrement": True}


def rebuild() -> dict[str, Any]:
    if op.get_bind().dialect.name != "sqlite":
        return {}
    return {"recreate": "always", "table_kwargs": AUTOINCREMENT}


def golden_link(table: str) -> sa.Column:
    link = sa.ForeignKey("golden_sets.id", ondelete="SET NULL", name=f"fk_{table}_golden_set")
    return sa.Column("golden_set_id", sa.Integer(), link, nullable=True)


def upgrade() -> None:
    op.create_table(
        "golden_sets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("artifact_id", sa.String(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["artifact_id"], ["artifacts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "number"),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table("versions", **rebuild()) as batch:
        batch.add_column(golden_link("versions"))
    with op.batch_alter_table("reference_runs", **rebuild()) as batch:
        batch.add_column(golden_link("reference_runs"))


def downgrade() -> None:
    with op.batch_alter_table("reference_runs", **rebuild()) as batch:
        batch.drop_column("golden_set_id")
    with op.batch_alter_table("versions", **rebuild()) as batch:
        batch.drop_column("golden_set_id")
    op.drop_table("golden_sets")
