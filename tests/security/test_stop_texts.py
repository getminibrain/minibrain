import time

import pytest

from minibrain.serve.sampling import MAX_STOP_CHARACTERS, StopCutter
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/completions"])
def test_a_stop_text_longer_than_the_limit_is_refused(harness: Harness, path: str) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    auth = {"Authorization": f"Bearer {secret}"}
    shape = {"messages": [{"role": "user", "content": "hi"}]} if "chat" in path else {"prompt": "hi"}
    longest = "x" * MAX_STOP_CHARACTERS
    assert harness.client.post(path, json={"model": BASE, "stop": [longest]} | shape, headers=auth).status_code == 200
    found = harness.client.post(path, json={"model": BASE, "stop": [longest + "y"]} | shape, headers=auth)
    assert found.status_code == 400 and found.json()["error"]["param"] == "stop"


def test_holding_back_the_longest_allowed_stop_stays_cheap() -> None:
    cutter = StopCutter(("x" * (MAX_STOP_CHARACTERS - 1) + "y",) * 4)
    cutter.feed("x" * 100_000)
    started = time.perf_counter()
    for _ in range(100):
        cutter.feed("z")
    assert time.perf_counter() - started < 1.0
