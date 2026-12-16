from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.data.splits import HELD_OUT
from minibrain.registry.models import Feedback, FeedbackStatus
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_access_groups import give_groups
from tests.test_answer import BANDS, MODEL, ask, indexed, key
from tests.test_retrieval import SLUG

SALARY = "75,000"
OUTSIDER = "outsider@example.com"


def kept_call(harness: Harness) -> dict[str, Any]:
    assert harness.client.put(f"/api/models/{SLUG}/request-bodies", json={"kept": True}).status_code == 200
    harness.backend.output = f"Engineer band 3 pays up to {SALARY} pounds [1]."
    headers = key(harness, ["hr"])
    answered = ask(harness, headers, BANDS)
    sent = {"model": MODEL, "response_id": answered["id"], "rating": "down", "comment": f"not {SALARY}"}
    assert harness.client.post("/v1/feedback", json=sent, headers=headers).status_code == 201
    harness.flush_logs()
    return answered


def seen_by(client: TestClient, request_id: int, feedback_id: int) -> dict[str, Any]:
    return {
        "request": client.get(f"/api/requests/{request_id}").json(),
        "list": client.get("/api/feedback").json(),
        "search": client.get("/api/feedback", params={"q": "band"}).json(),
        "detail": client.get(f"/api/feedback/{feedback_id}").json(),
        "modes": client.get(f"/api/models/{SLUG}/failure-modes").json(),
        "jobs": [client.get(f"/api/jobs/{job['id']}").json() for job in client.get("/api/jobs").json()["items"]],
    }


def test_kept_content_of_a_model_with_restricted_documents_shows_only_to_people_who_read_them(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    kept_call(harness)
    request_id = harness.client.get("/api/requests").json()["items"][0]["id"]
    feedback_id = harness.client.get("/api/feedback").json()["items"][0]["id"]
    assert SALARY in str(seen_by(harness.client, request_id, feedback_id)["detail"])
    builder = harness.person(Role.BUILDER, OUTSIDER)
    outside = seen_by(builder, request_id, feedback_id)
    assert SALARY not in str(outside)
    assert outside["request"]["body"] == "hidden" and outside["request"]["input"] is None
    assert [item["content"] for item in outside["list"]["items"]] == [False]
    assert outside["search"]["items"] == [] and outside["detail"]["content"] is False
    assert outside["modes"]["content"] is False
    give_groups(harness, OUTSIDER, ["hr"])
    inside = seen_by(builder, request_id, feedback_id)
    assert inside["request"]["body"] == "kept" and SALARY in inside["request"]["output"]
    assert inside["detail"]["content"] is True and SALARY in inside["detail"]["output"]
    assert inside["search"]["items"] and inside["modes"]["content"] is True


def test_removing_a_restricted_source_never_opens_what_the_model_wrote_from_it(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    kept_call(harness)
    request_id = harness.client.get("/api/requests").json()["items"][0]["id"]
    feedback_id = harness.client.get("/api/feedback").json()["items"][0]["id"]
    index = f"/api/models/{SLUG}/index"
    restricted = next(item for item in harness.client.get(index).json()["sources"] if item["access_groups"] == ["hr"])
    assert harness.client.delete(f"{index}/sources/{restricted['id']}").status_code == 200
    assert "salaries.md" not in str(harness.client.get(f"{index}/documents").json())
    builder = harness.person(Role.BUILDER, OUTSIDER)
    outside = seen_by(builder, request_id, feedback_id)
    assert SALARY not in str(outside) and outside["request"]["body"] == "hidden"
    assert outside["detail"]["content"] is False and outside["modes"]["content"] is False
    assert SALARY in str(seen_by(harness.client, request_id, feedback_id)["detail"])
    give_groups(harness, OUTSIDER, ["hr"])
    assert SALARY in str(seen_by(builder, request_id, feedback_id)["detail"])


def test_a_model_file_and_a_failure_mode_review_need_every_document_of_the_index(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    kept_call(harness)
    with harness.sessions() as session:
        item = session.scalars(select(Feedback)).one()
        item.status, item.split, item.label = FeedbackStatus.ACCEPTED, HELD_OUT, f"Band 3 pays up to {SALARY}"
        session.commit()
    builder = harness.person(Role.BUILDER, OUTSIDER)
    assert SALARY in harness.client.get(f"/api/models/{SLUG}/file").text
    exported = builder.get(f"/api/models/{SLUG}/file")
    assert exported.status_code == 200 and SALARY not in exported.text
    assert exported.json()["test_examples"] is None
    assert SALARY not in builder.get(f"/api/models/{SLUG}/model.yaml").text
    assert builder.post(f"/api/models/{SLUG}/failure-modes/999/review").status_code == 403
    assert harness.client.post(f"/api/models/{SLUG}/failure-modes/999/review").status_code == 404
