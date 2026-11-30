import sqlalchemy as sa
from alembic import op

revision = "0044"
down_revision = "0043"

TIMESTAMP = sa.DateTime(timezone=True)
AUTOINCREMENT = {"sqlite_autoincrement": True}


def upgrade() -> None:
    with op.batch_alter_table("models", table_kwargs=AUTOINCREMENT) as batch:
        batch.add_column(sa.Column("live_scoring", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("live_cursor", sa.Integer(), server_default="0", nullable=False))
    with op.batch_alter_table("versions") as batch:
        batch.add_column(sa.Column("general", sa.JSON(), nullable=True))
    op.create_table(
        "failure_modes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("named_by", sa.String(), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False),
        sa.Column("updated_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_failure_modes_model", "failure_modes", ["model_id"], unique=False)
    op.create_table(
        "live_scores",
        sa.Column("request_log_id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("at", TIMESTAMP, nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("metric", sa.String(), nullable=True),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column("scores", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("failure_mode_id", sa.Integer(), nullable=True),
        sa.Column("sampled_at", TIMESTAMP, nullable=False),
        sa.Column("scored_at", TIMESTAMP, nullable=True),
        sa.ForeignKeyConstraint(["failure_mode_id"], ["failure_modes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["request_log_id"], ["request_logs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("request_log_id"),
    )
    op.create_index("ix_live_scores_model", "live_scores", ["model_id", "at"], unique=False)
    op.create_index("ix_live_scores_state", "live_scores", ["model_id", "state"], unique=False)
    op.create_index("ix_live_scores_mode", "live_scores", ["failure_mode_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_live_scores_mode", table_name="live_scores")
    op.drop_index("ix_live_scores_state", table_name="live_scores")
    op.drop_index("ix_live_scores_model", table_name="live_scores")
    op.drop_table("live_scores")
    op.drop_index("ix_failure_modes_model", table_name="failure_modes")
    op.drop_table("failure_modes")
    with op.batch_alter_table("versions") as batch:
        batch.drop_column("general")
    with op.batch_alter_table("models", table_kwargs=AUTOINCREMENT) as batch:
        batch.drop_column("live_cursor")
        batch.drop_column("live_scoring")
