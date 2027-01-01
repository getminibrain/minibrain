from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from minibrain.ml.context import FinalError
from minibrain.models import rate_limit
from minibrain.models.rate_limit import DEFAULT_WAIT, LONGEST_WAIT, WAITS_PER_FILE, asked_wait
from minibrain.models.sources import HubSource
from minibrain.models.transfer import hub_errors
from minibrain.registry.models import JobEvent
from tests.conftest import Harness
from tests.fake_hub import FILES, REPO, REVISION, Quiet
from tests.test_models import add_tiny, download_tiny, rows


def reset_in(seconds: int) -> dict[str, str]:
    return {"RateLimit": f'"resolvers";r=0;t={seconds}', "RateLimit-Policy": '"fixed window";"resolvers";q=3000;w=300'}


def limit(monkeypatch: pytest.MonkeyPatch, *answers: dict[str, str]) -> list[dict[str, str]]:
    left = list(answers)
    monkeypatch.setattr(Quiet, "limits", left)
    return left


@pytest.mark.parametrize(
    ("headers", "wait"),
    [
        (reset_in(240), 241),
        ({"Retry-After": "30"}, 31),
        ({"RateLimit": '"api";r=3;t=12, "resolvers";r=0;t=55'}, 56),
        ({"Retry-After": "86400"}, LONGEST_WAIT),
        ({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, DEFAULT_WAIT + 1),
        ({}, DEFAULT_WAIT + 1),
    ],
)
def test_the_wait_is_what_the_hub_asks_for(headers: dict[str, str], wait: int) -> None:
    assert asked_wait(httpx.Response(429, headers=headers)) == wait


def test_a_limited_download_waits_and_finishes_in_the_same_attempt(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    download_tiny(harness)
    left = limit(monkeypatch, reset_in(0), reset_in(0))
    assert harness.worker(kinds=["download"]).run_once()
    assert left == []
    assert rows(harness)["tiny"]["availability"]["state"] == "available"
    job = harness.client.get("/api/jobs?kind=download").json()["items"][0]
    assert (job["status"], job["attempt"]) == ("succeeded", 1)
    with harness.sessions() as session:
        waits = list(session.scalars(select(JobEvent).where(JobEvent.name == "transfer.wait")))
    assert [(event.level, event.data) for event in waits] == [("warning", {"seconds": 1})] * 2
    assert "continuing in 1 s; a free HF_TOKEN" in waits[0].message


def test_a_download_still_limited_after_every_wait_names_the_fix(hub: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[int] = []
    monkeypatch.setattr(rate_limit.time, "sleep", slept.append)

    def read() -> bytes:
        with (
            httpx.Client() as client,
            hub_errors(REPO, REVISION),
            HubSource(REPO, REVISION, [], client).opened("config.json", 0) as (_, chunks),
        ):
            return b"".join(chunks)

    limit(monkeypatch, *[reset_in(240)] * WAITS_PER_FILE)
    with pytest.raises(FinalError, match="still limiting downloads, retry later; a free HF_TOKEN"):
        read()
    assert slept == [241] * WAITS_PER_FILE
    assert read() == FILES["config.json"]
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    limit(monkeypatch, *[reset_in(240)] * WAITS_PER_FILE)
    with pytest.raises(FinalError, match=r"retry later$"):
        read()


def test_adding_a_model_while_the_hub_limits_says_when_to_try_again(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit(monkeypatch, reset_in(120))
    refused = harness.client.post("/api/catalog/hub", json={"repo": REPO})
    assert refused.status_code == 409
    assert "is limiting requests, try again in 121 s; a free HF_TOKEN" in refused.json()["detail"]
