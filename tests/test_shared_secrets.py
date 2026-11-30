import base64
import logging
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from minibrain import object_store, shared_secrets
from minibrain.app import create_app
from minibrain.config_export import export, render
from minibrain.encryption import keys, rekey
from minibrain.registry.models import Setting
from minibrain.registry.settings_store import write
from minibrain.settings import Settings
from tests.conftest import FakeBackend, Harness, sign_in
from tests.test_leader import POSTGRES, needs_postgres

CLAIM = {"worker": {"id": "w", "host": "h", "kinds": ["eval"], "gpus": 1}, "wait": 0}


def main(settings: Settings) -> FastAPI:
    settings.home.mkdir(parents=True, exist_ok=True)
    return create_app(settings=settings, backend=FakeBackend(), background=False)


def shared_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    mounted = tmp_path / "run" / "master.key"
    mounted.parent.mkdir(exist_ok=True)
    mounted.write_text(base64.b64encode(os.urandom(32)).decode() + "\n")
    monkeypatch.setenv(keys.KEY_ENV, str(mounted))
    return mounted


def stored(app: FastAPI, name: str) -> str | None:
    with app.state.sessions() as session:
        return shared_secrets.stored(session, app.state.settings, name)


def test_tokens_are_sealed_in_the_database_and_copied_to_the_home_folder(harness: Harness) -> None:
    with harness.sessions() as session:
        rows = {row.key: row.value for row in session.query(Setting) if row.key.startswith(shared_secrets.PREFIX)}
    assert set(rows) == {shared_secrets.setting_key(name) for name in shared_secrets.TOKENS}
    for name in shared_secrets.TOKENS:
        value = harness.settings.secret(name)
        assert stored(harness.app, name) == value
        assert value not in str(rows[shared_secrets.setting_key(name)])
        assert str(rows[shared_secrets.setting_key(name)]["sealed"]).startswith("envelope1:")
        assert (harness.settings.secrets_dir() / name).read_text() == value


def test_rotation_reseals_the_tokens(harness: Harness) -> None:
    before = {name: harness.settings.secret(name) for name in shared_secrets.TOKENS}
    service = keys.keys_for(harness.settings)
    with harness.sessions() as session:
        rekey.rotate_key(session, service, "tester")
        session.commit()
        tally = rekey.run_pass(session, harness.app.state.store, service, rekey.Plan(rewrap=True))
        session.commit()
    assert tally.resealed >= len(shared_secrets.TOKENS) and tally.secrets_older == 0
    assert {name: stored(harness.app, name) for name in shared_secrets.TOKENS} == before


def test_an_install_keeps_the_token_files_it_had(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path / "home", web_dist=tmp_path / "web")
    settings.secrets_dir().mkdir(parents=True)
    old = {name: f"old-{name}" for name in shared_secrets.TOKENS}
    for name, value in old.items():
        (settings.secrets_dir() / name).write_text(value + "\n")
    (settings.secrets_dir() / object_store.CREDENTIAL_FILE).write_text("bucket-key\n")
    app = main(settings)
    assert {name: settings.secret(name) for name in old} == old
    assert {name: stored(app, name) for name in old} == old
    assert not object_store.secret_path(settings).exists()
    with app.state.sessions() as session:
        assert object_store.read_secret(session, settings) == "bucket-key"
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {old['worker_token']}"}
        assert client.post("/internal/worker/claim", json=CLAIM, headers=headers).status_code == 204


def test_the_environment_wins_and_seeds_the_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_GATEWAY_TOKEN", "from-the-environment")
    settings = Settings(home=tmp_path / "home", web_dist=tmp_path / "web")
    app = main(settings)
    assert settings.secret("gateway_token") == "from-the-environment"
    assert stored(app, "gateway_token") == "from-the-environment"
    assert not (settings.secrets_dir() / "gateway_token").exists()
    assert (settings.secrets_dir() / "worker_token").is_file()
    monkeypatch.delenv("MINIBRAIN_GATEWAY_TOKEN")
    again = Settings(home=settings.home, web_dist=settings.web_dist)
    main(again)
    assert again.secret("gateway_token") == "from-the-environment"


def test_a_second_main_reads_the_first_mains_tokens_and_bucket_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared_key(tmp_path, monkeypatch)
    database = f"sqlite:///{tmp_path / 'shared.db'}"
    first = Settings(home=tmp_path / "a", web_dist=tmp_path / "web", database=database)
    second = Settings(home=tmp_path / "b", web_dist=tmp_path / "web", database=database)
    one = main(first)
    with one.state.sessions() as session:
        object_store.write_secret(session, first, "saved-in-the-ui")
        session.commit()
    second.secrets_dir().mkdir(parents=True)
    (second.secrets_dir() / "gateway_token").write_text("made-by-the-second-main")
    two = main(second)
    for name in shared_secrets.TOKENS:
        assert second.secret(name) == first.secret(name)
        assert (second.secrets_dir() / name).read_text() == first.secret(name)
    with two.state.sessions() as session:
        assert object_store.read_secret(session, second) == "saved-in-the-ui"
    with TestClient(two) as client:
        sign_in(two, client)
        headers = {"Authorization": f"Bearer {first.secret('worker_token')}"}
        assert client.post("/internal/worker/claim", json=CLAIM, headers=headers).status_code == 204
        assert client.get("/api/settings/storage").json()["secret_set"] is True


def test_two_mains_starting_together_keep_one_set_of_tokens(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(home=tmp_path / "home", web_dist=tmp_path / "web")
    app = main(settings)
    with app.state.sessions() as session:
        session.query(Setting).filter(Setting.key.startswith(shared_secrets.PREFIX)).delete()
        session.commit()
    original = shared_secrets.first_value
    raced: list[str] = []

    def first_value(found: Settings, name: str) -> str:
        if not raced:
            raced.append(name)
            with app.state.sessions() as other:
                shared_secrets.store(other, found, name, "won-the-race")
                other.commit()
        return original(found, name)

    monkeypatch.setattr(shared_secrets, "first_value", first_value)
    fresh = Settings(home=settings.home, web_dist=settings.web_dist)
    assert shared_secrets.adopt(fresh, app.state.sessions) is True
    assert fresh.secret(raced[0]) == "won-the-race" == stored(app, raced[0])


def test_a_main_without_the_master_key_uses_its_own_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    database = f"sqlite:///{tmp_path / 'shared.db'}"
    first = Settings(home=tmp_path / "a", web_dist=tmp_path / "web", database=database)
    main(first)
    second = Settings(home=tmp_path / "b", web_dist=tmp_path / "web", database=database)
    with caplog.at_level(logging.ERROR, logger="minibrain.secrets"):
        main(second)
    assert "could not read the shared tokens" in caplog.text
    assert second.shared == {}
    assert second.secret("gateway_token") != first.secret("gateway_token")


def test_diagnostics_and_export_never_show_the_stored_bucket_key(harness: Harness) -> None:
    with harness.sessions() as session:
        write(session, object_store.KEY, {"kind": "s3", "endpoint": "https://s3.internal", "bucket": "b"})
        object_store.write_secret(session, harness.settings, "bucket-secret-value")
        session.commit()
    with harness.sessions() as session:
        text_out = render(*export(session, harness.settings))
    assert "bucket-secret-value" not in text_out and "MINIBRAIN_STORAGE_S3_SECRET" in text_out
    response = harness.client.get("/api/system/diagnostics")
    assert response.status_code == 200 and b"bucket-secret-value" not in response.content


@pytest.fixture
def two_postgres() -> Iterator[str]:
    assert POSTGRES is not None
    name = f"minibrain_{uuid.uuid4().hex[:8]}"
    admin = create_engine(POSTGRES, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'create database "{name}"'))
    yield POSTGRES.rsplit("/", 1)[0] + f"/{name}"
    with admin.connect() as connection:
        connection.execute(text(f'drop database "{name}" with (force)'))
    admin.dispose()


@needs_postgres
def test_mains_on_postgres_share_their_tokens(
    two_postgres: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared_key(tmp_path, monkeypatch)
    first = Settings(home=tmp_path / "a", web_dist=tmp_path / "web", database=two_postgres)
    second = Settings(home=tmp_path / "b", web_dist=tmp_path / "web", database=two_postgres)
    one, two = main(first), main(second)
    assert {name: second.secret(name) for name in shared_secrets.TOKENS} == {
        name: first.secret(name) for name in shared_secrets.TOKENS
    }
    with two.state.sessions() as session:
        assert shared_secrets.held_names(session) == set(shared_secrets.TOKENS)
    one.state.leader.release()
    two.state.leader.release()
