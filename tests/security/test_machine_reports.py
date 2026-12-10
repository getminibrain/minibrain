from dataclasses import replace

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.trial_placements import trials
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import join
from tests.test_flow import create_with_dataset
from tests.test_local_engines import ask_engine, standalone

KEY = QWEN3_0_6B.key
SMALL = replace(RACK, host="rack-1", accelerator="cpu", accelerator_name="", ram_bytes=1024**3, usable_bytes=0)


def rack_reports(harness: Harness, running: list[str]) -> dict[str, str]:
    worker = {"id": "w-rack-1", "host": SMALL.host, "kinds": ["train"], "pool": "rack", "hardware": SMALL.as_dict()}
    found = harness.internal("/check-in", {"worker": worker, "running": running})
    assert found.status_code == 200, found.text
    return {"Authorization": f"Bearer {found.json()['engine_token']}"}


@pytest.mark.parametrize("running", [[], [KEY]], ids=["silent", "reports the model running"])
def test_what_a_machine_reports_never_decides_where_a_model_is_placed_for_trying(
    harness: Harness, running: list[str]
) -> None:
    standalone(harness)
    create_with_dataset(harness)
    join(harness, "secure", replace(RACK, host="gpu-secure"))
    join(harness, "rack", SMALL)
    engine = rack_reports(harness, running)
    assert ask_engine(harness) == {"starts": True, "reason": None}
    with harness.sessions() as session:
        assert trials(session) == {KEY: "secure"}
    assert harness.client.get(f"/internal/gateway/bases/{KEY}", headers=engine).status_code == 403
