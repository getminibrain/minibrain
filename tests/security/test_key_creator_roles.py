from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey, User
from minibrain.settings import Settings
from tests.conftest import Harness
from tests.test_keys import chat, headers, two_models
from tests.test_proxy import AUTH, Proxied, as_person, csrf_for, proxied_install

BUILDER = "builder@example.com"
BASE_KEY = {"name": "app", "models": [{"kind": "base", "key": "base-one"}]}


@pytest.fixture
def proxied(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Proxied]:
    yield from proxied_install(settings, monkeypatch, AUTH)


def called(harness: Harness, key: dict[str, str]) -> int:
    harness.app.state.gateway_config.rebuild()
    return harness.client.post("/v1/chat/completions", headers=key, json=chat("base-one")).status_code


def test_a_key_answers_on_v1_only_while_its_creator_holds_a_role(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    builder = harness.person(Role.BUILDER, BUILDER)
    key = headers(builder.post("/api/keys", json=BASE_KEY).json())
    with harness.sessions() as session:
        creator = session.scalar(select(User.id).where(User.email == BUILDER))
    assert called(harness, key) == 200
    answers = []
    for role in ("viewer", "none", "builder"):
        assert harness.client.patch(f"/api/accounts/{creator}", json={"role": role}).status_code == 200
        answers.append(called(harness, key))
    assert answers == [200, 401, 200]


def test_a_key_stops_on_v1_when_its_creators_groups_no_longer_give_a_role(proxied: Proxied) -> None:
    client: TestClient = proxied.client()
    bea = as_person("bea", "bea@example.com", "ml-team")
    created = client.post(
        "/api/keys",
        json={"name": "app", "all_models": True, "expires_in_days": 30},
        headers=bea | csrf_for(client, bea),
    )
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]
    grants = proxied.app.state.gateway_config
    assert key_id in {grant.key_id for grant in grants.rebuild().keys.values()}
    assert client.get("/api/auth/session", headers=as_person("bea", "bea@example.com", "")).status_code == 200
    assert key_id not in {grant.key_id for grant in grants.rebuild().keys.values()}


def test_a_key_from_before_accounts_existed_keeps_answering(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    key = headers(harness.client.post("/api/keys", json=BASE_KEY).json())
    with harness.sessions() as session:
        session.execute(update(ApiKey).values(created_by_id=None))
        session.commit()
    assert called(harness, key) == 200
