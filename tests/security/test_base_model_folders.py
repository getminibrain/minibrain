import json
from pathlib import Path

import pytest

from minibrain.models.registry import model_dir, models_dir
from minibrain.registry.models import BaseModel, BaseModelStatus
from minibrain.registry.service import ConflictError
from tests.conftest import Harness

HOME_FILES = ("minibrain.db", "keys", "secrets")


def model_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "incoming"
    folder.mkdir()
    (folder / "config.json").write_text(json.dumps({"architectures": ["Qwen3ForCausalLM"]}))
    (folder / "model.safetensors").write_bytes(b"weights")
    (folder / "tokenizer.json").write_text("{}")
    return folder


@pytest.mark.parametrize("name", ["..", ".", " .. ", "...", "./..", "../models"])
def test_an_imported_base_gets_its_own_folder_under_models_whatever_its_name(
    harness: Harness, tmp_path: Path, name: str
) -> None:
    response = harness.client.post("/api/models/import", json={"name": name, "location": str(model_folder(tmp_path))})
    assert response.status_code == 202, response.text
    folder = model_dir(harness.settings, response.json()["key"])
    assert folder.parent == models_dir(harness.settings)
    assert folder.resolve().parent == models_dir(harness.settings).resolve()


@pytest.mark.parametrize("key", ["..", ".", "", "a/b", "../home"])
def test_a_key_that_is_not_one_folder_name_never_names_a_folder(harness: Harness, key: str) -> None:
    with pytest.raises(ConflictError):
        model_dir(harness.settings, key)


def test_deleting_a_base_with_a_dotted_key_never_removes_the_home(harness: Harness) -> None:
    with harness.sessions() as session:
        session.add(BaseModel(id="..", source="import", name="dots", status=BaseModelStatus.AVAILABLE))
        session.commit()
    models_dir(harness.settings).mkdir(parents=True, exist_ok=True)
    present = [name for name in HOME_FILES if (harness.settings.home / name).exists()]
    assert present
    harness.client.delete("/api/models/%2E%2E")
    for _ in range(5):
        harness.app.state.teardowns.run_once()
    assert all((harness.settings.home / name).exists() for name in present)
