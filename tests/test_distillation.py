from datetime import timedelta
from typing import Any

from sqlalchemy import select

from minibrain.data.dataset_versions import dataset_version_location, training_dataset_version
from minibrain.data.splits import read_split
from minibrain.registry.models import JobKind, RequestLog, Source, UpstreamRoute, now
from minibrain.registry.service import get_model
from tests.conftest import LABELS, Harness
from tests.fake_provider import FakeProvider
from tests.test_flow import finish
from tests.test_reference_models import add_reference, run_job, runs, score
from tests.test_upstream_routes import ROUTE, call, route_key, routed

SOURCE = "/api/sources/upstream-route"
NAME = "Ticket triage"
SLUG = "ticket-triage"


def logged(
    harness: Harness, rows: int, days_ago: int = 1, kept: bool = True, status: int = 200, answer: str | None = None
) -> None:
    with harness.sessions() as session:
        route = session.scalars(select(UpstreamRoute)).one()
        moment = now() - timedelta(days=days_ago)
        for index in range(rows):
            label = LABELS[index % len(LABELS)]
            session.add(
                RequestLog(
                    at=moment + timedelta(seconds=index),
                    model=ROUTE,
                    status=status,
                    latency_ms=120.0,
                    input=f"ticket {index} {days_ago} about {label}" if kept else None,
                    output=(answer or label) if kept else None,
                    response_id=f"chatcmpl-{days_ago}-{index}",
                    upstream_route_id=route.id,
                )
            )
        session.commit()


def window(days: int) -> dict[str, str]:
    return {"since": (now() - timedelta(days=days)).isoformat()}


def test_a_routes_kept_calls_in_a_range_become_a_source(harness: Harness, provider: FakeProvider) -> None:
    route = routed(harness, provider)
    call(harness, route_key(harness))
    harness.flush_logs()
    logged(harness, 30, days_ago=2)
    logged(harness, 5, days_ago=2, kept=False)
    logged(harness, 4, days_ago=2, status=500)
    logged(harness, 10, days_ago=20)
    counts = harness.client.get(f"/api/upstream-routes/{route['id']}/calls", params=window(7)).json()
    assert (counts["calls"], counts["kept"]) == (36, 31)
    response = harness.client.post(SOURCE, json={"route_id": route["id"]} | window(7))
    assert response.status_code == 201, response.text
    source = response.json()
    assert source["kind"] == "route"
    assert source["name"] == f"{ROUTE} calls"
    assert source["rows"] == 31
    assert [column["name"] for column in source["columns"]] == ["input", "output", "at", "response_id"]
    origin = source["upstream"]
    assert (origin["route"], origin["reference"], origin["rows"]) == (ROUTE, "openai reference", 31)
    rows = harness.client.get(f"/api/sources/{source['id']}/rows").json()
    assert rows["rows"][0][:2] == ["ticket 0 2 about billing", "billing"]
    again = harness.client.post(SOURCE, json={"route_id": route["id"]} | window(7))
    assert (again.status_code, again.json()["id"], again.json()["outcome"]) == (200, source["id"], "existing")
    every = harness.client.post(SOURCE, json={"route_id": route["id"], "name": "All calls"})
    assert every.json()["rows"] == 41


def test_a_range_without_kept_calls_says_how_to_get_them(harness: Harness, provider: FakeProvider) -> None:
    route = routed(harness, provider, request_bodies=False)
    call(harness, route_key(harness))
    harness.flush_logs()
    empty = harness.client.post(SOURCE, json={"route_id": route["id"]})
    assert empty.status_code == 422
    assert "Keep request inputs and answers" in empty.json()["detail"]
    backwards = {"route_id": route["id"], "since": now().isoformat(), "until": (now() - timedelta(days=1)).isoformat()}
    assert harness.client.post(SOURCE, json=backwards).status_code == 422
    assert harness.client.post(SOURCE, json={"route_id": 999}).status_code == 404


def test_a_range_without_a_time_zone_is_read_as_utc(harness: Harness, provider: FakeProvider) -> None:
    route = routed(harness, provider)
    logged(harness, 3, days_ago=2)
    naive = {"since": (now() - timedelta(days=7)).replace(tzinfo=None).isoformat()}
    counts = harness.client.get(f"/api/upstream-routes/{route['id']}/calls", params=naive)
    assert (counts.status_code, counts.json()["calls"]) == (200, 3)
    added = harness.client.post(SOURCE, json={"route_id": route["id"]} | naive)
    assert (added.status_code, added.json()["rows"]) == (201, 3)
    ending = {"since": (now() - timedelta(days=1)).isoformat(), "until": now().replace(tzinfo=None).isoformat()}
    assert harness.client.get(f"/api/upstream-routes/{route['id']}/calls", params=ending).status_code == 200


def test_a_model_trained_on_route_calls_is_scored_beside_the_reference_model(
    harness: Harness, provider: FakeProvider
) -> None:
    route = routed(harness, provider)
    logged(harness, 200)
    source = harness.client.post(SOURCE, json={"route_id": route["id"]}).json()
    dataset = harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]})
    assert dataset.status_code == 201, dataset.text
    mapping = dataset.json()["mapping"]
    assert (mapping["input_column"], mapping["label_column"]) == ("input", "output")
    model = harness.client.post("/api/models", json={"name": NAME, "preset": "classify", "dataset": SLUG})
    assert model.status_code == 201, model.text
    finish(harness, "eval", accuracy=0.5)
    plan = runs(harness, SLUG)["plan"]
    assert plan["rows"] > 0
    queued = score(harness, route["reference_model_id"], slug=SLUG)
    assert queued[0]["rows"] == plan["rows"]
    assert run_job(harness)
    scored = runs(harness, SLUG)["runs"][0]
    assert (scored["status"], scored["score"]) == ("ready", 1.0)
    assert scored["held_out"]["examples"] == plan["held_out_rows"]


def test_calls_answered_under_restrictive_terms_carry_the_warning_to_the_route_source_and_dataset(
    harness: Harness, provider: FakeProvider
) -> None:
    route = routed(harness, provider)
    listed = harness.client.get("/api/upstream-routes").json()["routes"][0]
    assert listed["terms_warning"].startswith("OpenAI's terms forbid using its outputs to train other models")
    logged(harness, 20)
    source = harness.client.post(SOURCE, json={"route_id": route["id"]}).json()
    assert source["upstream"]["terms_warning"] == listed["terms_warning"]
    dataset = harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]}).json()
    assert dataset["terms_warning"] == listed["terms_warning"]
    listed_datasets = harness.client.get("/api/datasets").json()
    assert [item["terms_warning"] for item in listed_datasets if item["slug"] == SLUG] == [listed["terms_warning"]]


def test_calls_answered_by_an_open_weight_model_carry_no_warning(harness: Harness, provider: FakeProvider) -> None:
    route = routed(harness, provider, "openai_compatible")
    assert harness.client.get("/api/upstream-routes").json()["routes"][0]["terms_warning"] is None
    logged(harness, 20)
    source = harness.client.post(SOURCE, json={"route_id": route["id"]}).json()
    assert source["upstream"]["terms_warning"] is None
    dataset = harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]}).json()
    assert dataset["terms_warning"] is None


PROVIDER_ANSWER = "the provider's own answer"
INPUTS = "Ticket inputs"


def stored(harness: Harness, source_id: int) -> bytes:
    with harness.sessions() as session:
        source = session.get(Source, source_id)
        assert source is not None and source.artifact_id is not None
        with harness.app.state.store.open(source.artifact_id) as handle:
            return handle.read()


def inputs_only(harness: Harness, provider: FakeProvider) -> dict[str, Any]:
    route = routed(harness, provider)
    logged(harness, 20, answer=PROVIDER_ANSWER)
    response = harness.client.post(SOURCE, json={"route_id": route["id"], "keep_answers": False})
    assert response.status_code == 201, response.text
    return response.json()


def listed_dataset(harness: Harness) -> dict[str, Any]:
    return next(item for item in harness.client.get("/api/datasets").json() if item["slug"] == SLUG)


def label_inputs(harness: Harness, reference: dict[str, Any]) -> dict[str, Any]:
    body = {"reference_model_id": reference["id"], "samples": 1}
    started = harness.client.post(f"/api/models/{SLUG}/labelling", json=body)
    assert started.status_code == 201, started.text
    assert harness.worker(kinds=[JobKind.LABEL]).run_once()
    return started.json()


def test_an_inputs_only_source_never_holds_the_providers_answers(harness: Harness, provider: FakeProvider) -> None:
    source = inputs_only(harness, provider)
    assert (source["name"], source["rows"]) == (f"{ROUTE} inputs", 20)
    assert [column["name"] for column in source["columns"]] == ["input", "output", "at", "response_id"]
    assert (source["upstream"]["answers_kept"], source["upstream"]["terms_warning"]) == (False, None)
    assert PROVIDER_ANSWER.encode() not in stored(harness, source["id"])
    rows = harness.client.get(f"/api/sources/{source['id']}/rows").json()["rows"]
    assert {row[1] for row in rows} == {""}
    assert rows[0][0] == "ticket 0 1 about billing"
    dataset = harness.client.post("/api/datasets", json={"name": INPUTS, "source_id": source["id"]}).json()
    assert (dataset["mapping"]["input_column"], dataset["mapping"]["label_column"]) == ("input", "output")
    assert (dataset["inputs_only"], dataset["terms_warning"]) == (True, None)
    assert (dataset["dataset_version"]["rows"], dataset["dataset_version"]["too_few_rows"]) == (20, None)
    kept = harness.client.post(SOURCE, json={"route_id": source["upstream"]["route_id"]}).json()
    assert (kept["upstream"]["answers_kept"], kept["id"] != source["id"]) == (True, True)
    assert kept["upstream"]["terms_warning"] is not None


def test_an_open_weight_teacher_answers_logged_inputs_into_the_review_queue(
    harness: Harness, provider: FakeProvider
) -> None:
    source = inputs_only(harness, provider)
    harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]})
    created = harness.client.post(
        "/api/models", json={"name": NAME, "preset": "classify", "labels": LABELS, "dataset": SLUG}
    )
    assert created.status_code == 201, created.text
    plan = harness.client.get(f"/api/models/{SLUG}/labelling").json()["plan"]
    assert (plan["unanswered"], plan["ready"]) == (20, 20)
    teacher = add_reference(harness, provider, "openai_compatible")
    references = harness.client.get("/api/reference-models").json()["models"]
    warned = {item["provider"]: item["terms_warning"] is not None for item in references}
    assert warned == {"openai": True, "openai_compatible": False}
    run = label_inputs(harness, teacher)
    assert run["rows"] == 20
    sent = provider.requests_to("openai_compatible")
    assert len(sent) == 20
    assert all(PROVIDER_ANSWER not in str(item.body) for item in sent)
    queue = harness.client.get("/api/feedback", params={"model": SLUG}).json()
    assert queue["total"] == 20
    assert {(item["origin"], item["status"], item["sent_by"]) for item in queue["items"]} == {
        ("labelling", "pending", "openai_compatible reference")
    }
    assert all(item["suggestion"] in LABELS for item in queue["items"])
    dataset = listed_dataset(harness)
    assert (dataset["inputs_only"], dataset["terms_warning"]) == (True, None)
    assert dataset["dataset_version"]["checks"][0]["title"] == "No answers yet"
    for item in queue["items"][:15]:
        review = harness.client.post(f"/api/feedback/{item['id']}/review", json={"decision": "accept"})
        assert review.status_code == 200, review.text
    assert trained_answers(harness) == {item["suggestion"] for item in queue["items"][:15]}


def trained_answers(harness: Harness) -> set[str]:
    with harness.sessions() as session:
        version = training_dataset_version(session, harness.settings, get_model(session, SLUG))
        location = dataset_version_location(session, harness.app.state.store, version)
        assert version.feedback_rows == 15
        splits = ("golden", "eval", "shots", "train")
        return {example.expected for name in splits for example in read_split(location, name)}


def test_inputs_answered_by_a_restricted_provider_keep_the_warning(harness: Harness, provider: FakeProvider) -> None:
    source = inputs_only(harness, provider)
    harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]})
    harness.client.post("/api/models", json={"name": NAME, "preset": "classify", "labels": LABELS, "dataset": SLUG})
    closed = harness.client.get("/api/reference-models").json()["models"][0]
    estimate = harness.client.post(f"/api/models/{SLUG}/labelling/estimate", json={"reference_model_id": closed["id"]})
    assert estimate.json()["terms_warning"] == closed["terms_warning"]
    label_inputs(harness, closed)
    dataset = listed_dataset(harness)
    assert dataset["terms_warning"] == closed["terms_warning"]
