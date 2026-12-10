from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.accounts import find_local
from minibrain.auth.config import AuthConfig
from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey, User
from tests.conftest import ADMIN_EMAIL, Harness

BUILDER = "builder@example.com"
VIEWER = "viewer@example.com"


def user_of(harness: Harness, email: str) -> User:
    with harness.sessions() as session:
        found = find_local(session, email)
        assert found is not None
        session.expunge(found)
        return found


def me(client: TestClient) -> dict[str, Any]:
    return client.get("/api/me").json()


def test_nobody_raises_their_own_role_groups_or_status(harness: Harness) -> None:
    builder = harness.person(Role.BUILDER, BUILDER)
    viewer = harness.person(Role.VIEWER, VIEWER)
    extra = {"role": "admin", "disabled": False, "access_groups": ["hr"], "groups": ["admins"], "source": "oidc"}
    for client, email in ((builder, BUILDER), (viewer, VIEWER)):
        own = user_of(harness, email)
        assert client.patch("/api/me", json={"name": "Renamed"} | extra).status_code == 200
        after = user_of(harness, email)
        assert (after.role, after.access_groups, after.groups, after.source) == (
            own.role,
            own.access_groups,
            own.groups,
            own.source,
        )
        assert client.patch(f"/api/accounts/{own.id}", json={"role": "admin"}).status_code == 403
        assert client.post("/api/accounts/bulk", json={"ids": [own.id], "role": "admin"}).status_code == 403
        assert client.post("/api/accounts", json={"email": "x@example.com", "role": "admin"}).status_code == 403
    assert me(builder)["role"] == "builder" and me(viewer)["role"] == "viewer"


def test_a_builder_never_makes_a_key_above_builder(harness: Harness) -> None:
    builder = harness.person(Role.BUILDER, BUILDER)
    for body in (
        {"name": "admin key", "all_models": True, "role": "admin", "expires_in_days": 30},
        {"name": "wide key", "all_models": True, "role": "builder"},
        {"name": "all docs", "all_models": True, "all_documents": True, "expires_in_days": 30},
    ):
        assert builder.post("/api/keys", json=body).status_code in (403, 422), body
    created = builder.post("/api/keys", json={"name": "app", "models": [{"kind": "base", "key": "x"}]})
    assert created.status_code == 404
    with harness.sessions() as session:
        assert session.scalars(select(ApiKey)).all() == []


def test_the_last_admin_is_never_demoted_or_turned_off(harness: Harness) -> None:
    admin = harness.client
    own = user_of(harness, ADMIN_EMAIL)
    for body in ({"role": "builder"}, {"role": "none"}, {"disabled": True}):
        refused = admin.patch(f"/api/accounts/{own.id}", json=body)
        assert refused.status_code == 422, body
    bulk = admin.post("/api/accounts/bulk", json={"ids": [own.id], "role": "viewer"}).json()
    assert bulk["changed"] == 0 and len(bulk["refused"]) == 1
    assert me(admin)["role"] == "admin"


def test_an_admin_whose_role_a_group_overrides_does_not_count_as_the_last_admin(harness: Harness) -> None:
    other = harness.person(Role.ADMIN, "mapped@example.com")
    with harness.sessions() as session:
        user = session.scalar(select(User).where(User.email == "mapped@example.com"))
        assert user is not None
        user.source, user.subject, user.groups = "oidc", "mapped", ["readers"]
        session.commit()
    harness.app.state.auth = AuthConfig(roles={"readers": Role.VIEWER, "owners": Role.ADMIN})
    assert me(other)["role"] == "viewer"
    own = user_of(harness, ADMIN_EMAIL)
    for body in ({"role": "builder"}, {"disabled": True}):
        assert harness.client.patch(f"/api/accounts/{own.id}", json=body).status_code == 422, body
    assert me(harness.client)["role"] == "admin"
    with harness.sessions() as session:
        user = session.scalar(select(User).where(User.email == "mapped@example.com"))
        assert user is not None
        user.groups = ["owners"]
        session.commit()
    assert me(other)["role"] == "admin"
    assert harness.client.patch(f"/api/accounts/{own.id}", json={"role": "builder"}).status_code == 200
