from minibrain.base_models import DEFAULT_BASE_MODEL
from scripts.release_smoke import MODEL, Api, demo_model
from tests.conftest import Harness


def test_the_smoke_model_trains_on_the_demo_set_it_adds_to_a_fresh_install(harness: Harness) -> None:
    assert harness.client.get(f"/api/datasets/{MODEL['dataset']}").status_code == 404

    slug = demo_model(Api(harness.client), DEFAULT_BASE_MODEL)

    model = harness.client.get(f"/api/models/{slug}")
    assert model.status_code == 200, model.text
    assert model.json()["dataset"] == MODEL["dataset"]
