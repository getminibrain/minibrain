import sqlalchemy as sa
from alembic import op

revision = "0043"
down_revision = "0042"

TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "rebases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("base_model", sa.String(), nullable=False),
        sa.Column("base_name", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_rebases_base", "rebases", ["base_model", "id"])
    op.create_table(
        "rebase_models",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rebase_id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("model_slug", sa.String(), nullable=False),
        sa.Column("model_name", sa.String(), nullable=False),
        sa.Column("from_base", sa.String(), nullable=False),
        sa.Column("source_number", sa.Integer(), nullable=True),
        sa.Column("version_id", sa.Integer(), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=True),
        sa.Column("skipped", sa.String(), nullable=True),
        sa.Column("promoted_at", TIMESTAMP, nullable=True),
        sa.Column("promoted_by", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["rebase_id"], ["rebases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["version_id"], ["versions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_rebase_models_rebase", "rebase_models", ["rebase_id"])
    op.create_index("ix_rebase_models_model", "rebase_models", ["model_id"])
    op.create_index("ix_rebase_models_version", "rebase_models", ["version_id"])


def downgrade() -> None:
    op.drop_table("rebase_models")
    op.drop_table("rebases")
