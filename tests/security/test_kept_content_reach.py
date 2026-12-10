from sqlalchemy import func, select

from minibrain.auth.roles import Role
from minibrain.registry.models import Feedback
from tests.conftest import Harness
from tests.test_feedback import chat
from tests.test_flow import SLUG
from tests.test_gateway import servable

KEPT_ANSWER = "billing"
KEPT_INPUT = "I was charged twice"


def feedback_count(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(Feedback.id))) or 0)


def test_a_viewer_never_reads_kept_inputs_and_answers(harness: Harness) -> None:
    headers = servable(harness)
    assert harness.client.put(f"/api/models/{SLUG}/request-bodies", json={"kept": True}).status_code == 200
    chat(harness, headers)
    harness.flush_logs()
    viewer = harness.person(Role.VIEWER)
    request = viewer.get("/api/requests").json()["items"][0]
    detail = viewer.get(f"/api/requests/{request['id']}").json()
    assert (detail["body"], detail["input"], detail["output"]) == ("hidden", None, None)
    rating = {"rating": "down", "input": "?", "response_id": request["response_id"]}
    refused = viewer.post(f"/api/models/{SLUG}/feedback", json=rating)
    assert refused.status_code == 422 and KEPT_ANSWER not in refused.text
    for blank in ("", "   ", "\n\t"):
        empty = viewer.post(f"/api/models/{SLUG}/feedback", json=rating | {"output": blank})
        assert empty.status_code == 422 and KEPT_ANSWER not in empty.text
    for blank in (" ", "   ", "\n\t"):
        asked = viewer.post(f"/api/models/{SLUG}/feedback", json=rating | {"input": blank, "output": "mine"})
        assert asked.status_code == 422 and KEPT_INPUT not in asked.text
    assert feedback_count(harness) == 0
    sent = viewer.post(f"/api/models/{SLUG}/feedback", json=rating | {"output": "my answer"})
    assert sent.status_code == 201 and sent.json()["output"] == "my answer"
    builder = harness.person(Role.BUILDER)
    kept = builder.post(f"/api/models/{SLUG}/feedback", json=rating | {"input": "again"})
    assert kept.status_code == 201 and kept.json()["output"] == KEPT_ANSWER
