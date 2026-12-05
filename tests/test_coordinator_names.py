from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from minibrain.registry.db import MIGRATIONS, make_engine

NOW = "2026-12-05 09:00:00.000000"


def moved_to(url: str, revision: str, down: bool = False) -> None:
    engine = make_engine(url, foreign_keys=False)
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["engine"] = engine
    if down:
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)
    engine.dispose()


def seed(url: str) -> None:
    engine = make_engine(url, foreign_keys=False)
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO app_settings (key, value, updated_at) VALUES (:key, '80', :now)"),
            {"key": "policy.main_busy_percent", "now": NOW},
        )
        connection.execute(
            sa.text(
                "INSERT INTO nodes (id, pool, host, roles, hardware, started_at, seen_at, state) "
                "VALUES ('local/box', 'local', 'box', '[\"main\", \"worker\"]', '{}', :now, :now, 'active')"
            ),
            {"now": NOW},
        )
        for key, kind in (("main_short:local/box", "main_short"), ("main:/data", "disk_low")):
            connection.execute(
                sa.text(
                    "INSERT INTO notifications (key, kind, category, needs_action, tone, text, href, action, role, "
                    "raised_at, updated_at, repeats) "
                    "VALUES (:key, :kind, 'machines', 0, 'warning', 'short', '/', '', 'admin', :now, :now, 0)"
                ),
                {"key": key, "kind": kind, "now": NOW},
            )
    engine.dispose()


def read(url: str) -> tuple[set[str], str, set[tuple[str, str]]]:
    engine = make_engine(url, foreign_keys=False)
    with engine.connect() as connection:
        settings = set(connection.execute(sa.text("SELECT key FROM app_settings WHERE key LIKE 'policy.%'")).scalars())
        roles = connection.execute(sa.text("SELECT roles FROM nodes WHERE id = 'local/box'")).scalar_one()
        alerts = {(row.key, row.kind) for row in connection.execute(sa.text("SELECT key, kind FROM notifications"))}
    engine.dispose()
    return settings, str(roles), alerts


def test_the_coordinator_rename_moves_policies_alerts_and_machine_roles_and_back(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'minibrain.db'}"
    moved_to(url, "0065")
    seed(url)

    moved_to(url, "0066")
    settings, roles, alerts = read(url)
    assert settings == {"policy.coordinator_busy_percent"}
    assert '"coordinator"' in roles and '"main"' not in roles and '"worker"' in roles
    assert alerts == {("coordinator_short:local/box", "coordinator_short"), ("coordinator:/data", "disk_low")}

    moved_to(url, "0065", down=True)
    assert read(url) == (
        {"policy.main_busy_percent"},
        roles.replace("coordinator", "main"),
        {("main_short:local/box", "main_short"), ("main:/data", "disk_low")},
    )
