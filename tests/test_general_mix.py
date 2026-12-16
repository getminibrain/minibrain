import socket
from pathlib import Path
from typing import Any

import pytest

import minibrain
from minibrain.base_models import BaseModelSpec
from minibrain.ml import train
from minibrain.ml.context import FinalError
from minibrain.ml.methods import DPO, FULL, GRPO, SFT
from minibrain.ml.planner import Settings, plan
from minibrain.tasks.general_ability import SUITES, suite_rows
from minibrain.tasks.general_mix import MIX, MOST_SHARE, general_rows, mix_digest, mix_rows
from tests.conftest import Harness
from tests.test_flow import SLUG, create_with_dataset
from tests.test_model_card import CARD, trained_card
from tests.test_training_plan import GIB, RTX_4090, base, register, worker_hardware
from tests.test_training_runs import job, summary, tiny_model, use_splits

WHEEL_BUDGET = 5 * 1024 * 1024
LONG_ENOUGH = 512


@pytest.fixture(scope="module")
def tiny(tmp_path_factory: pytest.TempPathFactory) -> BaseModelSpec:
    return tiny_model(tmp_path_factory.mktemp("tiny") / "weights")


def normalised(text: str) -> str:
    return " ".join(text.lower().split())


def mixed_job(tmp_path: Path, tiny: BaseModelSpec, rows: int, seed: int = 7, **recipe: Any) -> Any:
    asked = {"seq_len": LONG_ENOUGH, "overrides": ["seq_len"], "seed": seed, "general_share": 0.1}
    asked |= {"general_mix": MIX.record(rows, 0.1)} | recipe
    return job(tmp_path, tiny, SFT, recipe=asked)


def trained_rows(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    real = train.SFTTrainer

    def spy(**kwargs: Any) -> Any:
        seen["train"] = [tuple(row["input_ids"]) for row in kwargs["train_dataset"]]
        held = kwargs["eval_dataset"]
        seen["held_out"] = [] if held is None else [tuple(row["input_ids"]) for row in held]
        return real(**kwargs)

    monkeypatch.setattr(train, "SFTTrainer", spy)
    return seen


def general_ids(spec: Any, tiny: BaseModelSpec, recipe: dict[str, Any]) -> list[tuple[int, ...]]:
    inputs = train.method_inputs(
        spec, SFT, train.DEFAULT_RECIPE | recipe, train.Prompting.from_dict(spec.raw["prompting"])
    )
    return [tuple(item.tokens) for item in train.general_encoded(inputs, recipe, LONG_ENOUGH)]


def test_the_bundled_mix_is_pinned_licence_clean_and_small() -> None:
    assert mix_digest() == MIX.sha256
    assert (MIX.name, MIX.version, MIX.source, MIX.licence) == ("general-chat", 1, "OpenAssistant/oasst2", "Apache-2.0")
    assert MIX.path.is_relative_to(Path(minibrain.__file__).parent)
    assert MIX.path.stat().st_size < WHEEL_BUDGET
    rows = mix_rows()
    assert len(rows) > 2000
    assert all(set(row) == {"id", "prompt", "answer"} and row["prompt"] and row["answer"] for row in rows)
    assert len({row["id"] for row in rows}) == len(rows)


def test_the_mix_never_repeats_a_general_ability_question() -> None:
    scored = {normalised(str(row["prompt"])) for suite in SUITES for row in suite_rows(suite.key)}
    assert not scored & {normalised(row["prompt"]) for row in mix_rows()}


def test_the_share_is_of_all_rows_trained_on_and_zero_turns_it_off() -> None:
    assert general_rows(900, 0.1) == 100
    assert general_rows(1000, 0.2) == 250
    assert general_rows(900, 0) == general_rows(0, 0.1) == 0
    assert general_rows(900, 0.9) == general_rows(900, MOST_SHARE) == 900
    assert general_rows(1_000_000, 0.1) == len(mix_rows())


def test_only_supervised_runs_plan_the_mix_and_record_it() -> None:
    for method in (SFT, FULL):
        found = plan(base("qwen3-0.6b"), [RTX_4090], Settings(method=method), 160, 900)
        recipe = found.recipe()
        assert (found.rows, found.general, recipe["general_share"]) == (1000, 100, 0.1)
        assert recipe["general_mix"] == MIX.record(100, 0.1)
        assert recipe["general_mix"]["sha256"] == mix_digest()
    off = plan(base("qwen3-0.6b"), [RTX_4090], Settings(general_share=0), 160, 900)
    assert (off.rows, off.general, off.recipe()["general_share"]) == (900, 0, 0)
    assert "general_mix" not in off.recipe() and "general_share" in off.recipe()["overrides"]
    for method in (DPO, GRPO):
        other = plan(base("qwen3-0.6b"), [RTX_4090], Settings(method=method), 160, 900).recipe()
        assert "general_mix" not in other and "general_share" not in other


def test_a_version_records_its_mix_and_share_and_held_out_rows_never_change(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    url = f"/api/models/{SLUG}/versions"
    plain = harness.client.get(f"/api/models/{SLUG}/training-plan").json()
    mixed = harness.client.get(f"/api/models/{SLUG}/training-plan", params={"general_share": 0.2}).json()
    off = harness.client.get(f"/api/models/{SLUG}/training-plan", params={"general_share": 0}).json()
    assert (plain["general_rows"], mixed["general_rows"], off["general_rows"]) == (16, 36, 0)
    assert plain["defaults"]["general_share"] == 0.1
    assert plain["held_out_rows"] == mixed["held_out_rows"] == off["held_out_rows"] == 30
    assert harness.client.post(url, json={"kind": "lora", "general_share": 0.6}).status_code == 422
    version = harness.client.post(url, json={"kind": "lora", "general_share": 0.2})
    assert version.status_code == 201, version.text
    stored = version.json()["recipe"]
    assert stored["general_share"] == 0.2 and stored["general_mix"] == MIX.record(36, 0.2)
    claim = harness.claim(["train"])
    assert claim is not None
    assert claim["params"]["recipe"]["general_mix"] == MIX.record(36, 0.2)
    unmixed = harness.client.post(url, json={"kind": "lora", "general_share": 0}).json()["recipe"]
    assert unmixed["general_share"] == 0 and "general_mix" not in unmixed


def test_sampling_is_deterministic_per_seed_and_fits_the_sequence(
    tmp_path: Path, tiny: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8, 4)
    spec = mixed_job(tmp_path, tiny, 6)
    recipe = spec.raw["recipe"]
    first = general_ids(spec, tiny, recipe)
    assert len(first) == 6 and all(len(ids) <= LONG_ENOUGH for ids in first)
    assert general_ids(spec, tiny, recipe) == first
    assert general_ids(spec, tiny, recipe | {"seed": 8}) != first
    assert general_ids(spec, tiny, recipe | {"general_mix": None}) == []


def test_a_run_trains_on_the_mix_offline_and_keeps_it_out_of_the_held_out_rows(
    tmp_path: Path, tiny: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8, 4)
    seen = trained_rows(monkeypatch)

    def no_network(*_: Any, **__: Any) -> None:
        raise OSError("the general instruction mix must not reach the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    spec = mixed_job(tmp_path, tiny, 3)
    general = general_ids(spec, tiny, spec.raw["recipe"])
    train.main(spec)
    done = summary(spec)
    assert done["examples"] == 11 and done["general_mix"] == MIX.record(3, 0.1)
    assert set(general) <= set(seen["train"]) and len(seen["train"]) == 11
    assert len(seen["held_out"]) == 4 and not set(general) & set(seen["held_out"])


def test_a_worker_with_another_mix_refuses_the_run(
    tmp_path: Path, tiny: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8, 0)
    other = MIX.record(3, 0.1) | {"sha256": "0" * 64}
    with pytest.raises(FinalError, match="another release's general instruction mix"):
        train.main(mixed_job(tmp_path, tiny, 3, general_mix=other))


def test_the_model_card_names_the_mix_it_trained_on(harness: Harness) -> None:
    card = trained_card(harness)["card"]
    assert card["training"]["general_mix"] == MIX.record(13, 0.1)
    assert card["training"]["recipe"]["general_share"] == 0.1
    text = harness.client.get(f"{CARD}/1/card.md").text
    assert f"13 rows of general-chat v1, 10% share (SHA-256 {MIX.sha256}, OpenAssistant/oasst2, Apache-2.0)" in text


def test_the_notices_and_docs_name_the_pinned_mix() -> None:
    root = Path(minibrain.__file__).parent.parent
    for page in ("scripts/third_party_notices_head.md", "docs/build/training-recipes.md"):
        text = (root / page).read_text()
        assert MIX.sha256 in text and MIX.source in text and "Apache" in text, page
