from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Harness, tickets_csv

ESCAPES = (
    "{root}-private",
    "{root}/../{name}-private",
    "{root}/2025/../../{name}-private",
    "{root}/outside",
    "{root}/2025/\x00/../../{name}-private",
    "~/{name}",
    "file://{root}",
    "{name}",
)
ARTIFACT_IDS = (
    "..%2F..%2Fsecrets%2Fworker_token",
    "%2e%2e%2f%2e%2e%2fminibrain.db",
    "..",
    "0" * 63 + "/",
    "0" * 64 + "%00",
    "0" * 64 + "%2F..%2F..%2Fsecrets",
    "../" + "0" * 61,
)
FORMS = ("/api/sources/folders", "/api/sources/delta")


@pytest.fixture
def root(tmp_path: Path, harness: Harness) -> Path:
    allowed = tmp_path / "exports"
    (allowed / "2025").mkdir(parents=True)
    (allowed / "2025" / "jan.csv").write_bytes(tickets_csv(20))
    private = tmp_path / "exports-private"
    private.mkdir()
    (private / "salaries.csv").write_bytes(tickets_csv(20))
    (private / "_delta_log").mkdir()
    (allowed / "outside").symlink_to(private, target_is_directory=True)
    body = {"value": [str(allowed)]}
    harness.client.put("/api/policies/data_folders", json=body).raise_for_status()
    return allowed


def sources(client: TestClient) -> list[str]:
    return [str(source.get("path")) for source in client.get("/api/sources").json()]


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("escape", ESCAPES)
def test_a_builder_never_adds_a_server_folder_outside_the_allowed_roots(
    root: Path, people: dict[str, TestClient], form: str, escape: str
) -> None:
    builder = people["builder"]
    path = escape.format(root=root, name=root.name)
    answer = builder.post(form, json={"path": path})
    assert answer.status_code == 422, answer.text
    assert not any("private" in found for found in sources(builder))


def test_a_builder_adds_a_folder_inside_the_allowed_roots(root: Path, people: dict[str, TestClient]) -> None:
    answer = people["builder"].post("/api/sources/folders", json={"path": str(root / "2025")})
    assert answer.status_code == 201, answer.text


@pytest.mark.parametrize("artifact", ARTIFACT_IDS)
def test_an_artifact_id_never_names_a_path(harness: Harness, people: dict[str, TestClient], artifact: str) -> None:
    worker = {"Authorization": f"Bearer {harness.token}"}
    answers = (
        people["builder"].get(f"/api/artifacts/{artifact}"),
        harness.client.get(f"/internal/worker/artifacts/{artifact}", headers=worker),
        harness.client.get(f"/internal/gateway/artifacts/{artifact}", headers=harness.gateway_headers),
        harness.client.put(f"/internal/worker/artifacts/{artifact}", headers=worker, content=b"x"),
    )
    for answer in answers:
        assert answer.status_code in (400, 403, 404, 405, 411, 422), (answer.request.url, answer.text)
        assert b"worker_token" not in answer.content and b"SQLite" not in answer.content
