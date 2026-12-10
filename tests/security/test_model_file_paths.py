import json
from pathlib import Path

import pytest

from minibrain.model_file.spec import ModelFileError, load

HEAD = "name: Triage\ntask: classify\nlabels: [x, y]\nsource:\n  dataset: tickets\n"
SECRET = "AWS_SECRET=canary-outside-the-repo"


def repository(tmp_path: Path) -> Path:
    outside = tmp_path / "home" / "runner" / "secrets.jsonl"
    outside.parent.mkdir(parents=True)
    outside.write_text(json.dumps({"input": SECRET, "expected": "x"}) + "\n")
    repo = tmp_path / "work" / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "golden.jsonl").write_text(json.dumps({"input": "inside", "expected": "y"}) + "\n")
    (repo / "out.jsonl").symlink_to(outside)
    return repo


@pytest.mark.parametrize(
    "given", ["{outside}", "../../home/runner/secrets.jsonl", "tests/../../../home/runner/secrets.jsonl", "out.jsonl"]
)
def test_a_model_file_never_reads_test_examples_outside_its_folder(tmp_path: Path, given: str) -> None:
    repo = repository(tmp_path)
    path = given.format(outside=tmp_path / "home" / "runner" / "secrets.jsonl")
    (repo / "model.yaml").write_text(f"{HEAD}test_examples: {path}\n")
    with pytest.raises(ModelFileError, match="outside the model file's folder"):
        load(repo / "model.yaml")


def test_test_examples_beside_the_model_file_are_read(tmp_path: Path) -> None:
    repo = repository(tmp_path)
    (repo / "model.yaml").write_text(f"{HEAD}test_examples: tests/golden.jsonl\n")
    found = load(repo / "model.yaml").test_examples or []
    assert [item.input for item in found] == ["inside"]
