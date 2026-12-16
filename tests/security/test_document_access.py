import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_access_groups import give_groups, played, searched
from tests.test_answer import BANDS, PAY, WIDER_GROUPS, indexed, system_prompt
from tests.test_mcp import call, text_of
from tests.test_retrieval import SLUG

BUILDER = "builder@example.com"
SALARY = "75,000"


def keys(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(ApiKey.id))) or 0)


def model_key(extra: dict[str, Any], role: str | None = None) -> dict[str, Any]:
    body = {"name": "probe", "models": [{"kind": "custom", "key": SLUG}]} | extra
    return body | ({"role": role} if role else {})


def test_a_builder_cannot_make_a_key_that_reads_more_than_they_do(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    builder = harness.person(Role.BUILDER, BUILDER)
    before = keys(harness)
    for extra in ({"access_groups": ["hr"]}, {"access_groups": [" hr", "it"]}, {"all_documents": True}):
        refused = builder.post("/api/keys", json=model_key(extra))
        assert refused.status_code == 403, extra
    assert keys(harness) == before
    created = builder.post("/api/keys", json=model_key({}))
    assert created.status_code == 201
    widened = builder.put(f"/api/keys/{created.json()['id']}/documents", json={"access_groups": ["hr"]})
    assert widened.status_code == 403
    everything = builder.put(f"/api/keys/{created.json()['id']}/documents", json={"all_documents": True})
    assert everything.status_code == 403
    secret = created.json()["secret"]
    body = {"model": f"{SLUG}@0", "messages": [{"role": "user", "content": BANDS}]}
    for groups in WIDER_GROUPS:
        found = harness.client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {secret}"},
            json=body | {"retrieval": {"groups": groups}},
        )
        assert found.status_code == 200 and SALARY not in found.text, groups


def test_a_person_never_reads_another_groups_documents(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    builder = harness.person(Role.BUILDER, BUILDER)
    viewer = harness.person(Role.VIEWER, "reader@example.com")
    give_groups(harness, BUILDER, ["it"])
    for groups in WIDER_GROUPS:
        assert PAY not in searched(builder, BANDS, list(groups)), groups
    assert PAY not in searched(builder, BANDS)
    assert PAY not in played(viewer, BANDS)
    refused = viewer.post(f"/api/models/{SLUG}/index/search", json={"query": BANDS})
    assert refused.status_code == 403
    assert viewer.patch("/api/accounts/1", json={"access_groups": ["hr"]}).status_code == 403


def test_an_agent_reads_only_its_keys_groups(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    secret = harness.client.post("/api/keys", json=model_key({}, role="viewer")).json()["secret"]
    found = call(harness, secret, "call_model", {"model": f"{SLUG}@0", "prompt": BANDS})
    assert not found.is_error and SALARY not in json.dumps(text_of(found))
    assert SALARY not in system_prompt(harness)
    hr = harness.client.post("/api/keys", json=model_key({"access_groups": ["hr"]}, role="viewer") | {"name": "hr"})
    cited = call(harness, hr.json()["secret"], "call_model", {"model": f"{SLUG}@0", "prompt": BANDS})
    assert not cited.is_error and SALARY in system_prompt(harness)


def test_a_key_is_never_an_index_search(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    secret = harness.client.post("/api/keys", json=model_key({"all_documents": True}, role="builder")).json()["secret"]
    client = TestClient(harness.app, headers={"Authorization": f"Bearer {secret}"})
    assert client.post(f"/api/models/{SLUG}/index/search", json={"query": BANDS}).status_code == 403
    assert client.get(f"/api/models/{SLUG}/index/documents").status_code == 403


def test_a_builder_neither_lists_nor_removes_documents_of_groups_they_are_not_in(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    builder = harness.person(Role.BUILDER, BUILDER)
    index = f"/api/models/{SLUG}/index"
    everyone = harness.client.get(f"{index}/documents").json()
    listed = builder.get(f"{index}/documents").json()
    assert "salaries.md" in json.dumps(everyone) and "salaries.md" not in json.dumps(listed)
    assert listed["total"] == everyone["total"] - 1 and len(listed["items"]) == listed["total"]
    paged = builder.get(f"{index}/documents", params={"limit": 1}).json()
    assert len(paged["items"]) == 1 and paged["next_cursor"] is not None
    assert builder.get(f"{index}/documents", params={"q": "salaries"}).json() == {
        "items": [],
        "next_cursor": None,
        "total": 0,
    }
    sources = {item["id"]: item for item in builder.get(index).json()["sources"]}
    restricted = next(item for item in sources.values() if item["access_groups"] == ["hr"])
    assert restricted["files"] == [] and restricted["label"] == "A source in access groups you are not in"
    refused = builder.delete(f"{index}/sources/{restricted['id']}")
    assert refused.status_code == 403
    assert "salaries.md" in json.dumps(harness.client.get(f"{index}/documents").json())
    give_groups(harness, BUILDER, ["hr"])
    assert builder.delete(f"{index}/sources/{restricted['id']}").status_code == 200
