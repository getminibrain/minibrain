import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.data.names_models import LARGE, MODEL_ENV, SMALL, NamesChoice, names_choices, names_model
from minibrain.registry.models import AuditEvent
from tests.conftest import Harness

REVISION = "c" * 40
PIPELINE = {
    "config.cfg": b'[nlp]\nlang = "en"\n',
    "meta.json": json.dumps({"name": "core_web_sm", "version": "3.7.1"}).encode(),
    "ner/model": b"weights" * 100,
}
SETTINGS = "/api/settings/data"
DOWNLOAD = "/api/settings/data/names-model"


def pipeline_files() -> tuple[dict[str, Any], ...]:
    return tuple(
        {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        for name, data in sorted(PIPELINE.items())
    )


def write_pipeline(folder: Path) -> Path:
    for name, data in PIPELINE.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def names(harness: Harness) -> dict[str, Any]:
    found = harness.client.get(SETTINGS)
    assert found.status_code == 200, found.text
    return found.json()["names"]


@pytest.fixture
def names_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MODEL_ENV, raising=False)


@pytest.fixture
def tiny_hub(hub: Path, monkeypatch: pytest.MonkeyPatch, names_on: None) -> Path:
    repo = hub / "spacy" / SMALL / "resolve" / REVISION
    write_pipeline(repo)
    choice = NamesChoice(SMALL, f"spacy/{SMALL}", REVISION, "3.7.1", pipeline_files())
    choices = {SMALL: choice}
    monkeypatch.setattr("minibrain.api.names_models.names_choices", lambda: choices)
    monkeypatch.setattr("minibrain.api.names_models.names_choice", choices.get)
    return hub


def test_the_pinned_choices_are_the_hugging_face_spacy_pipelines() -> None:
    found = names_choices()
    assert list(found) == [LARGE, SMALL]
    assert {choice.repo for choice in found.values()} == {"spacy/en_core_web_lg", "spacy/en_core_web_sm"}
    assert all(len(choice.revision) == 40 and choice.version == "3.7.1" for choice in found.values())
    assert 600_000_000 < found[LARGE].size_bytes < 700_000_000
    assert 10_000_000 < found[SMALL].size_bytes < 20_000_000
    assert found[LARGE].recommended and not found[SMALL].recommended
    for choice in found.values():
        paths = {entry["path"] for entry in choice.files}
        assert {"config.cfg", "meta.json", "ner/model", "tok2vec/model", "vocab/strings.json"} <= paths
        assert not any(path.endswith(".whl") for path in paths)
        assert all(len(entry["sha256"]) == 64 for entry in choice.files)


def test_settings_say_names_are_not_scrubbed_until_a_model_is_downloaded(harness: Harness, names_on: None) -> None:
    status = names(harness)
    assert (status["model"], status["source"], status["off"], status["job"]) == (None, None, False, None)
    assert status["folder"] == str(harness.settings.home / "pii")
    assert [(item["name"], item["recommended"], item["downloaded"]) for item in status["choices"]] == [
        (LARGE, True, False),
        (SMALL, False, False),
    ]
    assert harness.client.get("/api/system/install").json()["names"]["model"] is None


def test_an_admin_downloads_a_names_model_as_a_job_into_the_home_folder(harness: Harness, tiny_hub: Path) -> None:
    started = harness.client.post(DOWNLOAD, json={"model": SMALL})
    assert started.status_code == 202, started.text
    job = started.json()["job"]
    assert (job["model"], job["status"]) == (SMALL, "queued")
    assert harness.client.post(DOWNLOAD, json={"model": SMALL}).status_code == 409
    assert harness.worker(kinds=["names_model"]).run_once()
    status = names(harness)
    folder = harness.settings.home / "pii" / SMALL
    assert (status["model"], status["version"], status["source"], status["path"]) == (
        SMALL,
        "3.7.1",
        "download",
        str(folder),
    )
    assert status["job"] is None
    assert [item["downloaded"] for item in status["choices"]] == [True]
    assert (folder / "ner" / "model").read_bytes() == PIPELINE["ner/model"]
    assert not (harness.settings.home / "pii" / f".{SMALL}.download").exists()
    install = harness.client.get("/api/system/install").json()
    assert (install["names"]["model"], install["software"]["spacy"] is not None) == (SMALL, True)
    with harness.sessions() as session:
        [event] = session.scalars(select(AuditEvent).where(AuditEvent.action == "names_model.download"))
        assert (event.target, event.detail["repo"]) == (SMALL, f"spacy/{SMALL}")


def test_only_an_admin_downloads_and_never_offline(
    harness: Harness, tiny_hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    builder = harness.person(Role.BUILDER)
    assert builder.get(SETTINGS).json()["names"]["model"] is None
    assert builder.post(DOWNLOAD, json={"model": SMALL}).status_code == 403
    assert harness.client.post(DOWNLOAD, json={"model": "xx_ent_wiki_sm"}).status_code == 422
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    refused = harness.client.post(DOWNLOAD, json={"model": SMALL})
    assert refused.status_code == 409
    assert str(harness.settings.home / "pii") in refused.json()["detail"]
    assert names(harness)["offline"] is True


def test_the_large_model_wins_and_the_environment_overrides_or_turns_names_off(
    harness: Harness, names_on: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = harness.settings.home
    write_pipeline(home / "pii" / SMALL)
    assert names(harness)["model"] == SMALL
    write_pipeline(home / "pii" / LARGE)
    assert names(harness)["model"] == LARGE
    copied = write_pipeline(tmp_path / "copied" / "en_core_web_md")
    monkeypatch.setenv(MODEL_ENV, str(copied))
    status = names(harness)
    assert (status["model"], status["source"], status["environment"]) == ("en_core_web_md", "environment", str(copied))
    monkeypatch.setenv(MODEL_ENV, SMALL)
    assert names(harness)["model"] == SMALL
    monkeypatch.setenv(MODEL_ENV, str(tmp_path / "missing"))
    assert names(harness)["model"] is None
    monkeypatch.setenv(MODEL_ENV, "none")
    status = names(harness)
    assert (status["model"], status["off"]) == (None, True)
    assert names_model(home) is None
