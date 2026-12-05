import sqlalchemy as sa
from alembic import op

revision = "0066"
down_revision = "0065"

POLICIES = ("busy_percent", "busy_minutes", "disk_free_gb", "api_p95_ms")
SHORT = "short"


def rename_policies(bind: sa.Connection, old: str, new: str) -> None:
    for name in POLICIES:
        bind.execute(
            sa.text("UPDATE app_settings SET key = :new WHERE key = :old"),
            {"old": f"policy.{old}_{name}", "new": f"policy.{new}_{name}"},
        )


def rename_notifications(bind: sa.Connection, old: str, new: str) -> None:
    bind.execute(
        sa.text("UPDATE notifications SET kind = :new WHERE kind = :old"),
        {"old": f"{old}_{SHORT}", "new": f"{new}_{SHORT}"},
    )
    for prefix_old, prefix_new in ((f"{old}_{SHORT}:", f"{new}_{SHORT}:"), (f"{old}:", f"{new}:")):
        bind.execute(
            sa.text("UPDATE notifications SET key = :new || substr(key, :start) WHERE key LIKE :pattern"),
            {"new": prefix_new, "start": len(prefix_old) + 1, "pattern": f"{prefix_old}%"},
        )


def rename_roles(bind: sa.Connection, old: str, new: str) -> None:
    nodes = sa.table("nodes", sa.column("id", sa.String()), sa.column("roles", sa.JSON()))
    for node, roles in bind.execute(sa.select(nodes.c.id, nodes.c.roles)).all():
        if old in (roles or []):
            renamed = [new if role == old else role for role in roles]
            bind.execute(nodes.update().where(nodes.c.id == node).values(roles=renamed))


def rename(old: str, new: str) -> None:
    bind = op.get_bind()
    rename_policies(bind, old, new)
    rename_notifications(bind, old, new)
    rename_roles(bind, old, new)


def upgrade() -> None:
    rename("main", "coordinator")


def downgrade() -> None:
    rename("coordinator", "main")
