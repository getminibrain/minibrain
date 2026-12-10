import pytest

from minibrain.base_models import DEFAULT_BASE_MODEL
from scripts.release_smoke import MODEL, SLOW_STOP_SECONDS, Api, arguments, demo_model
from tests.conftest import Harness


def test_the_smoke_model_trains_on_the_demo_set_it_adds_to_a_fresh_install(harness: Harness) -> None:
    assert harness.client.get(f"/api/datasets/{MODEL['dataset']}").status_code == 404

    slug = demo_model(Api(harness.client), DEFAULT_BASE_MODEL)

    model = harness.client.get(f"/api/models/{slug}")
    assert model.status_code == 200, model.text
    assert model.json()["dataset"] == MODEL["dataset"]


def test_the_smoke_takes_the_stop_time_it_may_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["release_smoke.py", "--slow-stop", "30"])

    assert arguments().slow_stop == 30
    monkeypatch.setattr("sys.argv", ["release_smoke.py"])
    assert arguments().slow_stop == SLOW_STOP_SECONDS
