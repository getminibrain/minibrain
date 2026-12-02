from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0055"
down_revision = "0054"

TIMESTAMP = sa.DateTime(timezone=True)
STARTER = "fk_jobs_started_by_id"
ACTIVE = sa.text("status IN ('queued', 'running', 'paused')")
OPEN = sa.text("resolved_at IS NULL")


def keep() -> dict[str, Any]:
    if op.get_bind().dialect.name == "sqlite":
        return {"recreate": "always", "table_kwargs": {"sqlite_autoincrement": True}}
    return {}


def active_key() -> None:
    op.drop_index("uq_jobs_active_key", table_name="jobs")
    op.create_index(
        "uq_jobs_active_key", "jobs", ["idempotency_key"], unique=True, sqlite_where=ACTIVE, postgresql_where=ACTIVE
    )


def upgrade() -> None:
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.add_column(sa.Column("started_by_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(STARTER, "users", ["started_by_id"], ["id"], ondelete="SET NULL")
    active_key()
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("needs_action", sa.Boolean(), nullable=False),
        sa.Column("tone", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("href", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("raised_at", TIMESTAMP, nullable=False),
        sa.Column("updated_at", TIMESTAMP, nullable=False),
        sa.Column("resolved_at", TIMESTAMP, nullable=True),
        sa.Column("repeats", sa.Integer(), nullable=False),
        sa.CheckConstraint("(person_id IS NULL) <> (role IS NULL)", name="ck_notifications_one_recipient"),
        sa.ForeignKeyConstraint(["person_id"], ["users.id"], name="fk_notifications_person_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sqlite_autoincrement=True,
    )
    op.create_index(
        "uq_notifications_open_key", "notifications", ["key"], unique=True, sqlite_where=OPEN, postgresql_where=OPEN
    )
    op.create_index("ix_notifications_raised", "notifications", ["raised_at"], unique=False)
    op.create_index("ix_notifications_person", "notifications", ["person_id"], unique=False)
    op.create_table(
        "notification_reads",
        sa.Column("notification_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("read_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(
            ["notification_id"],
            ["notifications.id"],
            name="fk_notification_reads_notification_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_notification_reads_user_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("notification_id", "user_id"),
    )
    op.create_table(
        "notification_mutes",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("muted_at", TIMESTAMP, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_notification_mutes_user_id", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "category"),
    )


def downgrade() -> None:
    op.drop_table("notification_mutes")
    op.drop_table("notification_reads")
    op.drop_index("ix_notifications_person", table_name="notifications")
    op.drop_index("ix_notifications_raised", table_name="notifications")
    op.drop_index("uq_notifications_open_key", table_name="notifications")
    op.drop_table("notifications")
    with op.batch_alter_table("jobs", **keep()) as batch:
        batch.drop_constraint(STARTER, type_="foreignkey")
        batch.drop_column("started_by_id")
    active_key()
