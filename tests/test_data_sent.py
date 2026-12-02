from datetime import datetime
from typing import Any

import pytest

from minibrain.registry.models import JobKind
from tests.conftest import Harness
from tests.fake_provider import FakeProvider, fake_provider
from tests.test_flow import SLUG, create_on_data
from tests.test_labelling import LABELLING, model_on_tickets
from tests.test_labelling import SLUG as TICKETS
from tests.test_reference_models import add_reference, allow, runs, score


@pytest.fixture
def provider() -> Any:
    with fake_provider() as fake:
        yield fake


def sent_of(harness: Harness, key: str) -> list[dict[str, Any]]:
    row = next(item for item in harness.client.get("/api/models").json() if item["key"] == key)
    return row["data_sent"]


def test_a_model_whose_rows_went_to_a_provider_is_marked_with_the_date_and_run(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    create_on_data(harness)
    assert sent_of(harness, SLUG) == []
    reference = add_reference(harness, provider, "openai", name="GPT reference")
    score(harness, reference["id"])
    assert harness.worker(kinds=[JobKind.REFERENCE]).run_once()
    run = runs(harness)["runs"][0]
    [sent] = sent_of(harness, SLUG)
    assert (sent["kind"], sent["job"], sent["name"]) == ("reference", run["job_id"], "GPT reference")
    assert (sent["provider"], sent["destination"], sent["rows"]) == ("openai", "OpenAI", run["rows"])
    assert run["rows"] > 0
    assert datetime.fromisoformat(sent["at"]).date() == datetime.fromisoformat(run["created_at"]).date()
    assert harness.client.delete(f"/api/models/{SLUG}/reference-runs/{run['id']}").status_code == 204
    assert runs(harness)["runs"] == [] and sent_of(harness, SLUG) == [sent]


def test_an_openai_compatible_address_is_named_by_its_host_and_newest_runs_come_first(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    create_on_data(harness)
    first = add_reference(harness, provider, "anthropic", name="Claude reference")
    second = add_reference(harness, provider, "openai_compatible", name="Local vLLM")
    score(harness, first["id"])
    score(harness, second["id"])
    assert sent_of(harness, SLUG) == []
    while harness.worker(kinds=[JobKind.REFERENCE]).run_once():
        pass
    sent = sent_of(harness, SLUG)
    assert [item["name"] for item in sent] == ["Local vLLM", "Claude reference"]
    assert [item["destination"] for item in sent] == ["127.0.0.1", "Anthropic"]


def test_rows_labelled_by_a_teacher_mark_the_model_and_inside_the_network_does_not(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    model_on_tickets(harness)
    inside = add_reference(harness, provider, "openai_compatible", name="Our vLLM", inside_network=True)
    request = {"reference_model_id": inside["id"], "samples": 1, "rows": 4}
    assert harness.client.post(LABELLING, json=request).status_code == 201
    assert harness.worker(kinds=[JobKind.LABEL]).run_once()
    assert sent_of(harness, TICKETS) == []
    outside = add_reference(harness, provider, "google", name="Gemini teacher")
    request = {"reference_model_id": outside["id"], "samples": 1, "rows": 4}
    assert harness.client.post(LABELLING, json=request).status_code == 201
    assert harness.worker(kinds=[JobKind.LABEL]).run_once()
    [sent] = sent_of(harness, TICKETS)
    assert (sent["kind"], sent["name"], sent["destination"]) == ("labelling", "Gemini teacher", "Google")
