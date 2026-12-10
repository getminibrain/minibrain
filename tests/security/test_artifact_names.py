import hashlib
import io
import tarfile
from pathlib import Path

import pytest

from minibrain.artifacts import ArtifactError, ArtifactStore, Packing, plain_name
from minibrain.registry.models import Artifact
from minibrain.worker import LEASE_HEADER, Worker
from tests.conftest import Harness
from tests.test_flow import add_version, create_with_dataset
from tests.test_worker import FAKE

RACK = "rack"
PLANTED = "planted-by-a-worker.pth"
PAYLOAD = b"import os\n"


def rack_headers(harness: Harness, artifact_name: str, lease: str = "") -> dict[str, str]:
    return {
        "Authorization": f"Bearer {harness.join_token(RACK)}",
        "X-Artifact-Kind": "adapter",
        "X-Artifact-Packing": "file",
        "X-Artifact-Name": artifact_name,
        LEASE_HEADER: lease,
    }


def escaping_name(harness: Harness) -> str:
    depth = len(harness.settings.home.parts) + 4
    return "../" * depth + str(harness.settings.home.parent / PLANTED).lstrip("/")


def upload(harness: Harness, data: bytes, artifact_name: str, lease: str = "") -> int:
    artifact_id = hashlib.sha256(data).hexdigest()
    path = f"/internal/worker/artifacts/{artifact_id}"
    return harness.client.put(path, content=data, headers=rack_headers(harness, artifact_name, lease)).status_code


def registered(harness: Harness, data: bytes) -> Artifact | None:
    with harness.sessions() as session:
        return session.get(Artifact, hashlib.sha256(data).hexdigest())


def test_a_worker_never_names_an_artifact_outside_the_folder_it_is_unpacked_in(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    claim = harness.claim(["train"], "rack-1", RACK)
    assert claim is not None
    for name in (escaping_name(harness), "..", ".", "adapter/../../x", "", "..\\..\\x", "a" * 256):
        assert upload(harness, PAYLOAD, name, claim["token"]) == 422, name
    assert registered(harness, PAYLOAD) is None
    artifact_id = hashlib.sha256(PAYLOAD).hexdigest()
    body = {"token": claim["token"], "result": {"summary": {}}, "outputs": {"adapter": artifact_id}}
    headers = {"Authorization": f"Bearer {harness.join_token(RACK)}"}
    completed = harness.client.post(f"/internal/worker/jobs/{claim['job_id']}/complete", json=body, headers=headers)
    assert completed.status_code != 204
    assert not (harness.settings.home.parent / PLANTED).exists()
    assert upload(harness, PAYLOAD, "adapter.safetensors", claim["token"]) == 200


def test_an_artifact_already_named_with_a_path_is_never_unpacked(harness: Harness) -> None:
    artifact_id = harness.upload(PAYLOAD, "adapter", "file", "adapter.bin")
    name = escaping_name(harness)
    with harness.sessions() as session:
        found = session.get(Artifact, artifact_id)
        assert found is not None
        found.name = name
        session.commit()
    local = harness.worker(kinds=["eval"], modules=FAKE)
    assert isinstance(local, Worker)
    with pytest.raises(ArtifactError, match="not a plain file name"):
        local.material({"id": artifact_id, "packing": "file", "name": name})
    assert not (harness.settings.home.parent / PLANTED).exists()


@pytest.mark.parametrize(
    "name",
    ["", ".", "..", "a/b", "a\\b", "tab\tname", "line\nfeed", "nul\x00", "bell\x07", "del\x7f", "x" * 256, "é" * 128],
)
def test_a_plain_name_has_no_folder_control_character_or_excess_length(name: str) -> None:
    assert not plain_name(name)


@pytest.mark.parametrize("name", ["adapter", "log.txt", "model-00001-of-00002.safetensors", "x" * 255, "é" * 127])
def test_ordinary_names_are_plain(name: str) -> None:
    assert plain_name(name)


def tar_of(*members: tuple[tarfile.TarInfo, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for info, data in members:
            info.size = len(data) if info.isfile() else 0
            archive.addfile(info, io.BytesIO(data) if info.isfile() else None)
    return buffer.getvalue()


def member(name: str, kind: bytes = tarfile.REGTYPE, target: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    return info


def hostile_tar(case: str, outside: Path) -> list[tuple[tarfile.TarInfo, bytes]]:
    return {
        "dot-dot": [(member("../escaped.txt"), b"x")],
        "absolute": [(member(str(outside)), b"x")],
        "link-out": [(member("out", tarfile.SYMTYPE, "../../.."), b""), (member("out/escaped.txt"), b"x")],
        "absolute-link": [(member("passwd", tarfile.SYMTYPE, "/etc/passwd"), b"")],
        "hard-link-out": [(member("hosts", tarfile.LNKTYPE, "/etc/hosts"), b"")],
        "device": [(member("null", tarfile.CHRTYPE), b"")],
    }[case]


@pytest.mark.parametrize("case", ["dot-dot", "absolute", "link-out", "absolute-link", "hard-link-out", "device"])
def test_tar_artifacts_never_unpack_outside_their_folder(tmp_path: Path, case: str) -> None:
    store = ArtifactStore(tmp_path / "home" / "artifacts", tmp_path / "home" / "cache")
    outside = tmp_path / "absolute-escape.txt"
    stored = store.put_stream(io.BytesIO(tar_of(*hostile_tar(case, outside))))
    before = set(tmp_path.rglob("*"))
    try:
        tree = store.materialize(stored.id, Packing.TAR, "adapter")
    except tarfile.FilterError:
        assert not (store.cache / stored.id / ".complete").exists()
    else:
        assert case == "absolute"
        assert (tree / str(outside).lstrip("/")).is_file()
    created = set(tmp_path.rglob("*")) - before
    assert all(path.is_relative_to(store.cache) and not path.is_symlink() for path in created)
    assert not outside.exists()
