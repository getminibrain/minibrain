from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from minibrain.api import keys as keys_api
from minibrain.auth.key_access import MODELS_ONLY
from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey, AuditEvent, Feedback, Model, User
from minibrain.registry.service import create_key
from tests.conftest import Harness
from tests.fake_hub import FILES
from tests.test_accounts import csrf
from tests.test_flow import SLUG, add_key, create_model, create_on_data, create_with_dataset, deploy, finish

CUSTOM = ("custom", SLUG)
BASE = ("base", "base-one")


def chat(model: str) -> dict:
    return {"model": model, "messages": [{"role": "user", "content": "I was charged twice"}]}


def two_models(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "base"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    harness.client.post(
        "/api/models/import", json={"name": "Base One", "source_type": "folder", "location": str(folder)}
    )
    harness.worker(kinds=["import"]).run_once()
    assert harness.client.post("/api/models/base-one/deploy", json={"deployed": True}).status_code == 200
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)


def headers(created: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {created['secret']}"}


def test_one_key_covers_several_models(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    both = headers(add_key(harness, CUSTOM, BASE))
    names = [model["id"] for model in harness.client.get("/v1/models", headers=both).json()["data"]]
    assert set(names) == {SLUG, f"{SLUG}@0", "base-one"}
    for model in (SLUG, "base-one"):
        assert harness.client.post("/v1/chat/completions", headers=both, json=chat(model)).status_code == 200
    narrow = headers(add_key(harness, BASE))
    refused = harness.client.post("/v1/chat/completions", headers=narrow, json=chat(SLUG))
    assert refused.status_code == 403 and SLUG in refused.json()["detail"]
    missing = harness.client.post("/v1/chat/completions", headers=narrow, json=chat("nope"))
    assert missing.status_code == 404


def test_scopes_change_and_keys_revoke(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    created = add_key(harness, BASE)
    assert [model["key"] for model in created["models"]] == ["base-one"]
    body = {"models": [{"kind": "custom", "key": SLUG}]}
    updated = harness.client.put(f"/api/keys/{created['id']}/models", json=body).json()
    assert [(model["kind"], model["name"]) for model in updated["models"]] == [("custom", "Support Triage")]
    auth = headers(created)
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat(SLUG)).status_code == 200
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat("base-one")).status_code == 403
    assert harness.client.put(f"/api/keys/{created['id']}/models", json={"models": []}).status_code == 422
    assert harness.client.delete(f"/api/keys/{created['id']}").status_code == 204
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat(SLUG)).status_code == 401
    with harness.sessions() as session:
        actions = [event.action for event in session.query(AuditEvent).order_by(AuditEvent.id)]
    assert [action for action in actions if action.startswith("key.")] == ["key.create", "key.update", "key.revoke"]


def test_a_key_left_with_no_models_has_no_access(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    orphan = add_key(harness, CUSTOM, name="only-custom")
    add_key(harness, CUSTOM, BASE, name="both")
    harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert harness.client.delete(f"/api/models/{SLUG}").status_code == 202
    harness.settle()
    keys = harness.client.get("/api/keys").json()
    found = [(key["name"], key["all_models"], [model["key"] for model in key["models"]], key["status"]) for key in keys]
    assert found == [("both", False, ["base-one"], "active"), ("only-custom", False, [], "no_access")]
    auth = headers(orphan)
    assert harness.client.get("/v1/models", headers=auth).json()["data"] == []
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat("base-one")).status_code == 403
    with harness.sessions() as session:
        assert session.query(ApiKey).count() == 2


def test_keys_need_a_known_model(harness: Harness) -> None:
    create_with_dataset(harness)
    unknown = {"name": "x", "models": [{"kind": "base", "key": "nope"}]}
    assert harness.client.post("/api/keys", json=unknown).status_code == 404
    assert harness.client.post("/api/keys", json={"name": "x", "models": []}).status_code == 422


def test_keys_need_a_name_unique_per_model(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    custom = [{"kind": "custom", "key": SLUG}]
    assert harness.client.post("/api/keys", json={"models": custom}).status_code == 422
    assert harness.client.post("/api/keys", json={"name": "   ", "models": custom}).status_code == 422
    assert harness.client.post("/api/keys", json={"name": "x" * 61, "models": custom}).status_code == 422
    first = harness.client.post("/api/keys", json={"name": " helpdesk ", "models": custom})
    assert first.status_code == 201 and first.json()["name"] == "helpdesk"
    clash = harness.client.post("/api/keys", json={"name": "HelpDesk", "models": custom})
    assert clash.status_code == 409
    assert clash.json()["detail"] == "A key called HelpDesk already calls Support Triage."
    base = [{"kind": "base", "key": "base-one"}]
    assert harness.client.post("/api/keys", json={"name": "helpdesk", "models": base}).status_code == 201
    both = harness.client.post("/api/keys", json={"name": "helpdesk", "models": custom + base})
    assert both.status_code == 409


def all_models_key(client: TestClient, name: str = "everything") -> Response:
    return client.post("/api/keys", json={"name": name, "all_models": True}, headers=csrf(client))


def test_an_all_models_key_reaches_models_added_later(harness: Harness, tmp_path: Path) -> None:
    created = all_models_key(harness.client)
    assert created.status_code == 201
    key = created.json()
    assert (key["all_models"], key["models"], key["status"]) == (True, [], "active")
    two_models(harness, tmp_path)
    auth = headers(key)
    names = [model["id"] for model in harness.client.get("/v1/models", headers=auth).json()["data"]]
    assert set(names) == {SLUG, f"{SLUG}@0", "base-one"}
    for model in (SLUG, f"{SLUG}@0", "base-one"):
        assert harness.client.post("/v1/chat/completions", headers=auth, json=chat(model)).status_code == 200
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat("nope")).status_code == 404
    harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert harness.client.delete(f"/api/models/{SLUG}").status_code == 202
    harness.settle()
    assert harness.client.post("/v1/chat/completions", headers=auth, json=chat(SLUG)).status_code == 404
    rows = {row["key"]: row["key_count"] for row in harness.client.get("/api/models").json()}
    assert rows["base-one"] == 1


def test_builders_make_all_models_keys_that_expire_within_90_days(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    builder = harness.person(Role.BUILDER)
    refused = all_models_key(builder)
    assert refused.status_code == 403
    assert refused.json()["detail"] == (
        "A Builder's key for all models or for agents expires within 90 days; an Admin's key can last longer"
    )
    short = builder.post(
        "/api/keys", json={"name": "agent", "all_models": True, "expires_in_days": 90}, headers=csrf(builder)
    )
    assert short.status_code == 201 and short.json()["all_models"] is True
    own = builder.post(
        "/api/keys", json={"name": "app", "models": [{"kind": "custom", "key": SLUG}]}, headers=csrf(builder)
    )
    assert own.status_code == 201
    widen = builder.put(f"/api/keys/{own.json()['id']}/models", json={"all_models": True}, headers=csrf(builder))
    assert widen.status_code == 403
    brief = builder.post(
        "/api/keys",
        json={"name": "brief", "models": [{"kind": "custom", "key": SLUG}], "expires_in_days": 30},
        headers=csrf(builder),
    )
    wider = builder.put(f"/api/keys/{brief.json()['id']}/models", json={"all_models": True}, headers=csrf(builder))
    assert wider.status_code == 200 and wider.json()["all_models"] is True
    both = {"name": "x", "all_models": True, "models": [{"kind": "custom", "key": SLUG}]}
    assert harness.client.post("/api/keys", json=both).status_code == 422
    everything = all_models_key(harness.client).json()
    clash = all_models_key(harness.client)
    assert clash.status_code == 409 and clash.json()["detail"] == "A key called everything already calls every model."
    narrow = harness.client.put(
        f"/api/keys/{everything['id']}/models", json={"models": [{"kind": "base", "key": "base-one"}]}
    )
    assert narrow.status_code == 200 and narrow.json()["all_models"] is False
    with harness.sessions() as session:
        events = [
            (event.action, event.detail["scope"])
            for event in session.query(AuditEvent).order_by(AuditEvent.id)
            if event.action.startswith("key.")
        ]
    assert events == [
        ("key.create", "all"),
        ("key.create", "models"),
        ("key.create", "models"),
        ("key.update", "all"),
        ("key.create", "all"),
        ("key.update", "models"),
    ]


def test_builders_see_and_change_only_their_own_keys(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    admins = add_key(harness, CUSTOM, name="admins")
    builder = harness.person(Role.BUILDER)
    body = {"name": "builders", "models": [{"kind": "base", "key": "base-one"}]}
    mine = builder.post("/api/keys", json=body, headers=csrf(builder)).json()
    assert mine["created_by"] == "builder@example.com"
    assert [key["name"] for key in builder.get("/api/keys").json()] == ["builders"]
    assert [key["name"] for key in harness.client.get("/api/keys").json()] == ["builders", "admins"]
    assert builder.delete(f"/api/keys/{admins['id']}", headers=csrf(builder)).status_code == 404
    scope = {"models": [{"kind": "base", "key": "base-one"}]}
    assert builder.put(f"/api/keys/{admins['id']}/models", json=scope, headers=csrf(builder)).status_code == 404
    assert builder.delete(f"/api/keys/{mine['id']}", headers=csrf(builder)).status_code == 204
    assert harness.client.delete(f"/api/keys/{admins['id']}").status_code == 204
    assert harness.client.get("/api/keys").json() == []


def test_keys_take_an_expiry_within_the_policy(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    custom = [{"kind": "custom", "key": SLUG}]
    assert harness.client.get("/api/keys/expiry").json() == {"max_days": None}
    soon = harness.client.post("/api/keys", json={"name": "soon", "models": custom, "expires_in_days": 7}).json()
    lasts = datetime.fromisoformat(soon["expires_at"]) - datetime.fromisoformat(soon["created_at"])
    assert lasts.days in (6, 7)
    assert harness.client.put("/api/policies/key_expiry_days", json={"value": 30}).status_code == 200
    assert harness.client.get("/api/keys/expiry").json() == {"max_days": 30}
    late = harness.client.post("/api/keys", json={"name": "late", "models": custom, "expires_in_days": 90})
    assert late.status_code == 422


def test_turning_an_account_off_revokes_its_keys(harness: Harness, tmp_path: Path) -> None:
    two_models(harness, tmp_path)
    kept = headers(add_key(harness, BASE, name="admins"))
    body = {"name": "builders", "models": [{"kind": "base", "key": "base-one"}]}
    builder = harness.person(Role.BUILDER)
    theirs = headers(builder.post("/api/keys", json=body, headers=csrf(builder)).json())
    other = harness.person(Role.BUILDER, "other@example.com")
    stray = headers(other.post("/api/keys", json=body | {"name": "others"}, headers=csrf(other)).json())
    assert harness.client.post("/v1/chat/completions", headers=theirs, json=chat("base-one")).status_code == 200
    with harness.sessions() as session:
        ids = {user.email: user.id for user in session.scalars(select(User))}
    listed = {person["email"]: person["api_keys"] for person in harness.client.get("/api/accounts").json()["people"]}
    assert (listed["builder@example.com"], listed["other@example.com"]) == (1, 1)
    off = harness.client.patch(f"/api/accounts/{ids['builder@example.com']}", json={"disabled": True})
    assert off.status_code == 200 and off.json()["api_keys"] == 0
    assert harness.client.post("/v1/chat/completions", headers=theirs, json=chat("base-one")).status_code == 401
    assert harness.client.post("/v1/chat/completions", headers=kept, json=chat("base-one")).status_code == 200
    with harness.sessions() as session:
        revoked = session.scalars(select(AuditEvent).where(AuditEvent.action == "key.revoke")).all()
        assert [(event.detail["name"], event.detail["reason"]) for event in revoked] == [
            ("builders", "its creator's account was turned off")
        ]
        session.execute(update(User).where(User.id == ids["other@example.com"]).values(disabled=True))
        session.commit()
    harness.app.state.gateway_config.rebuild()
    assert harness.client.post("/v1/chat/completions", headers=stray, json=chat("base-one")).status_code == 401


OTHER = "other-triage"
THEIR_TICKET = "Order 7731 for Dana Whitlock never arrived"


def two_custom_models(harness: Harness) -> None:
    create_model(harness)
    create_model(harness, "Other Triage")
    for slug in (SLUG, OTHER):
        assert harness.client.post(f"/api/models/{slug}/deploy", json={"deployed": True}).status_code == 200
        assert harness.client.put(f"/api/models/{slug}/request-bodies", json={"kept": True}).status_code == 200


def their_call(harness: Harness, auth: dict[str, str]) -> str:
    body = {"model": OTHER, "messages": [{"role": "user", "content": THEIR_TICKET}]}
    reply = harness.client.post("/v1/chat/completions", headers=auth, json=body)
    assert reply.status_code == 200, reply.text
    harness.flush_logs()
    return reply.json()["id"]


def test_a_key_for_one_model_reaches_nothing_of_another(harness: Harness) -> None:
    two_custom_models(harness)
    mine = headers(add_key(harness, CUSTOM, name="mine"))
    response_id = their_call(harness, headers(add_key(harness, ("custom", OTHER), name="theirs")))
    listed = [model["id"] for model in harness.client.get("/v1/models", headers=mine).json()["data"]]
    assert listed and all(name.partition("@")[0] == SLUG for name in listed)
    refused = {
        "chat": ("/v1/chat/completions", chat(OTHER)),
        "chat by version": ("/v1/chat/completions", chat(f"{OTHER}@0")),
        "text": ("/v1/completions", {"model": OTHER, "prompt": "Order 7731"}),
        "feedback": ("/v1/feedback", {"model": OTHER, "response_id": response_id, "rating": "down"}),
    }
    for name, (path, body) in refused.items():
        reply = harness.client.post(path, headers=mine, json=body)
        assert reply.status_code in (403, 404), (name, reply.status_code)
        assert THEIR_TICKET not in reply.text and "Whitlock" not in reply.text
    borrowed = {"model": SLUG, "response_id": response_id, "rating": "down"}
    missing = harness.client.post("/v1/feedback", headers=mine, json=borrowed)
    assert missing.status_code == 422 and "Whitlock" not in missing.text
    sent = harness.client.post("/v1/feedback", headers=mine, json=borrowed | {"input": "my own words"})
    assert sent.status_code == 201, sent.text
    with harness.sessions() as session:
        item = session.get(Feedback, sent.json()["id"])
        assert item is not None and (item.input, item.output) == ("my own words", None)


API_READS = (
    "/api/models/{model}",
    "/api/models/{model}/preview",
    "/api/models/{model}/golden",
    "/api/models/{model}/feedback/summary",
    "/api/models/{model}/feedback/training-rows",
    "/api/models/{model}/index/documents",
    "/api/models/{model}/traffic",
    "/api/requests?model={model}",
    "/api/feedback?model={model}",
    "/api/jobs",
    "/api/audit",
)


def test_a_key_without_mcp_access_reads_nothing_on_the_api(harness: Harness) -> None:
    two_custom_models(harness)
    mine = headers(add_key(harness, CUSTOM, name="mine"))
    their_call(harness, headers(add_key(harness, ("custom", OTHER), name="theirs")))
    for model in (SLUG, OTHER):
        for path in API_READS:
            reply = harness.client.get(path.format(model=model), headers=mine)
            assert reply.status_code == 403 and reply.json()["detail"] == MODELS_ONLY, path
            assert "Whitlock" not in reply.text
    assert harness.client.post("/api/keys", headers=mine, json={"name": "x", "all_models": True}).status_code == 403


def test_a_key_and_its_scope_change_are_stored_with_their_audit_or_not_at_all(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_models(harness, tmp_path)
    created = add_key(harness, BASE)

    def broken(*_args: object) -> None:
        raise RuntimeError("audit store down")

    monkeypatch.setattr(keys_api, "audit", broken)
    with pytest.raises(RuntimeError):
        harness.client.post("/api/keys", json={"name": "half", "models": [{"kind": "custom", "key": SLUG}]})
    with pytest.raises(RuntimeError):
        harness.client.put(f"/api/keys/{created['id']}/models", json={"models": [{"kind": "custom", "key": SLUG}]})
    with harness.sessions() as session:
        assert session.scalars(select(ApiKey.name)).all() == [created["name"]]
    [kept] = harness.client.get("/api/keys").json()
    assert [model["key"] for model in kept["models"]] == ["base-one"]


def test_a_key_names_each_model_once(harness: Harness) -> None:
    create_model(harness)
    with harness.sessions() as session:
        model = session.scalars(select(Model)).one()
        with pytest.raises(IntegrityError):
            create_key(session, "twice", models=[model, model])
            session.flush()
