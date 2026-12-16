from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.accounts import refresh_external
from minibrain.auth.config import AuthConfig
from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey, AuditEvent, User
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_answer import BANDS, MODEL, PAY, ask, indexed, key, seen
from tests.test_retrieval import SLUG

READER = "reader@example.com"


def account_id(harness: Harness, email: str) -> int:
    with harness.sessions() as session:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        return user.id


def give_groups(harness: Harness, email: str, groups: list[str]) -> dict[str, Any]:
    changed = harness.client.patch(f"/api/accounts/{account_id(harness, email)}", json={"access_groups": groups})
    assert changed.status_code == 200, changed.text
    return changed.json()


def played(client: TestClient, question: str) -> set[str]:
    body = {"model": MODEL, "messages": [{"role": "user", "content": question}]}
    reply = client.post("/api/playground/chat/completions", json=body)
    assert reply.status_code == 200, reply.text
    return seen(reply.json())


def searched(client: TestClient, query: str, groups: list[str] | None = None) -> set[str]:
    body: dict[str, Any] = {"query": query} | ({"groups": groups} if groups is not None else {})
    found = client.post(f"/api/models/{SLUG}/index/search", json=body)
    assert found.status_code == 200, found.text
    return {hit["title"] for hit in found.json()["hits"]}


def test_an_admin_gives_an_account_access_groups_and_the_playground_follows(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    viewer = harness.person(Role.VIEWER, READER)
    assert PAY not in played(viewer, BANDS)
    account = give_groups(harness, READER, [" hr ", "hr", "it"])
    assert account["access_groups"] == ["hr", "it"] and account["groups"] == []
    assert PAY in played(viewer, BANDS)
    viewer_refused = viewer.patch(f"/api/accounts/{account_id(harness, READER)}", json={"access_groups": ["x"]})
    assert viewer_refused.status_code == 403
    event = harness.client.get("/api/audit").json()["events"][0]
    assert event["action"] == "account.update" and event["detail"]["to"]["access_groups"] == ["hr", "it"]
    give_groups(harness, READER, [])
    assert PAY not in played(viewer, BANDS)


def test_index_search_reads_as_the_caller(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    builder = harness.person(Role.BUILDER, "builder@example.com")
    assert PAY in searched(harness.client, BANDS)
    assert PAY not in searched(builder, BANDS)
    assert PAY not in searched(builder, BANDS, ["hr"])
    give_groups(harness, "builder@example.com", ["hr"])
    assert PAY in searched(builder, BANDS)
    assert PAY not in searched(builder, BANDS, ["sales"])
    assert PAY not in searched(harness.client, BANDS, ["sales"])


def test_a_key_gets_only_access_groups_its_creator_is_in(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    builder = harness.person(Role.BUILDER, "builder@example.com")
    body = {"name": "helpdesk", "models": [{"kind": "custom", "key": SLUG}], "access_groups": ["hr"]}
    refused = builder.post("/api/keys", json=body)
    assert refused.status_code == 403 and "not in hr" in refused.json()["detail"]
    give_groups(harness, "builder@example.com", ["hr"])
    created = builder.post("/api/keys", json=body)
    assert created.status_code == 201 and created.json()["access_groups"] == ["hr"]
    headers = {"Authorization": f"Bearer {created.json()['secret']}"}
    assert PAY in seen(ask(harness, headers, BANDS))
    give_groups(harness, "builder@example.com", ["it"])
    with harness.sessions() as session:
        stored = session.scalar(select(ApiKey).where(ApiKey.name == "helpdesk"))
        assert stored is not None and stored.access_groups is None
        trimmed = session.scalar(select(AuditEvent).where(AuditEvent.action == "key.documents"))
        assert trimmed is not None and trimmed.detail["reason"] == "its creator left these access groups"
    harness.gateway.state.gateway_config.poll(0)
    assert PAY not in seen(ask(harness, headers, BANDS))


def test_an_admins_key_keeps_any_access_group(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    headers = key(harness, ["hr"])
    assert PAY in seen(ask(harness, headers, BANDS))
    with harness.sessions() as session:
        stored = session.scalar(select(ApiKey).where(ApiKey.access_groups.is_not(None)))
        assert stored is not None and stored.access_groups == ["hr"]


def test_a_provider_group_change_at_sign_in_trims_the_persons_keys(harness: Harness) -> None:
    with harness.sessions() as session:
        user = User(email="sso@example.com", name="Sso", source="oidc", subject="s-1", role="builder", groups=["hr"])
        session.add(user)
        session.flush()
        session.add(ApiKey(name="sso-key", prefix="mb_x", digest="d", created_by_id=user.id, access_groups=["hr"]))
        session.commit()
        refresh_external(session, AuthConfig(), user, "sso@example.com", ["sales"])
        session.commit()
        stored = session.scalar(select(ApiKey).where(ApiKey.name == "sso-key"))
        assert stored is not None and stored.access_groups is None


def admins_key(harness: Harness, everything: bool) -> tuple[TestClient, dict[str, str]]:
    second = harness.person(Role.ADMIN, "second@example.com")
    body = {"name": f"app-{everything}", "models": [{"kind": "custom", "key": SLUG}], "all_documents": everything}
    created = second.post("/api/keys", json=body | {"access_groups": [] if everything else ["hr"]})
    assert created.status_code == 201, created.text
    return second, {"Authorization": f"Bearer {created.json()['secret']}"}


def test_demoting_an_admin_takes_document_access_from_their_keys(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    _, everything = admins_key(harness, True)
    _, hr = admins_key(harness, False)
    assert PAY in seen(ask(harness, everything, BANDS)) and PAY in seen(ask(harness, hr, BANDS))
    demoted = harness.client.patch(
        f"/api/accounts/{account_id(harness, 'second@example.com')}", json={"role": "builder"}
    )
    assert demoted.status_code == 200, demoted.text
    with harness.sessions() as session:
        stored = session.scalars(select(ApiKey).where(ApiKey.name.startswith("app-"))).all()
        assert [(item.all_documents, item.access_groups) for item in stored] == [(False, None), (False, None)]
    harness.gateway.state.gateway_config.poll(0)
    assert PAY not in seen(ask(harness, everything, BANDS)) and PAY not in seen(ask(harness, hr, BANDS))


def test_a_key_reads_only_groups_its_creator_holds_even_when_its_stored_grant_is_wider(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    _, everything = admins_key(harness, True)
    with harness.sessions() as session:
        user = session.scalar(select(User).where(User.email == "second@example.com"))
        assert user is not None
        user.role = Role.BUILDER.value
        session.commit()
    harness.gateway.state.gateway_config.poll(0)
    assert PAY not in seen(ask(harness, everything, BANDS))


def test_an_external_admin_leaving_the_admin_list_has_their_keys_trimmed(harness: Harness) -> None:
    with harness.sessions() as session:
        user = User(email="boss@example.com", name="Boss", source="oidc", subject="s-2", role=None, groups=["hr"])
        session.add(user)
        session.flush()
        session.add(ApiKey(name="boss-key", prefix="mb_y", digest="e", created_by_id=user.id, all_documents=True))
        session.commit()
        listed = AuthConfig(admins=frozenset({"boss@example.com"}))
        refresh_external(session, listed, user, "boss.new@example.com", ["hr"])
        session.commit()
        stored = session.scalar(select(ApiKey).where(ApiKey.name == "boss-key"))
        assert stored is not None and stored.all_documents is False
