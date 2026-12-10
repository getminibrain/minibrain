import hashlib
from typing import Any

from sqlalchemy import select

from minibrain.registry.models import Artifact, AuditEvent
from minibrain.worker import LEASE_HEADER
from tests.conftest import Harness
from tests.test_flow import add_version, create_with_dataset

RACK = "rack"
OTHER = "gpu"


def put(harness: Harness, data: bytes, kind: str, lease: str = "", pool: str = RACK, **extra: str) -> int:
    headers = {
        "Authorization": f"Bearer {harness.join_token(pool)}",
        "X-Artifact-Kind": kind,
        "X-Artifact-Packing": "file",
        "X-Artifact-Name": f"{kind}.bin",
        LEASE_HEADER: lease,
    } | extra
    artifact_id = hashlib.sha256(data).hexdigest()
    return harness.client.put(f"/internal/worker/artifacts/{artifact_id}", content=data, headers=headers).status_code


def registered(harness: Harness, data: bytes) -> Artifact | None:
    with harness.sessions() as session:
        return session.get(Artifact, hashlib.sha256(data).hexdigest())


def claimed(harness: Harness, kind: str, pool: str = RACK) -> dict[str, Any]:
    claim = harness.claim([kind], f"{pool}-1", pool)
    assert claim is not None, f"no {kind} job for {pool}"
    return claim


def training(harness: Harness) -> dict[str, Any]:
    create_with_dataset(harness)
    add_version(harness, "lora")
    return claimed(harness, "train")


def test_a_worker_uploads_nothing_without_a_lease(harness: Harness) -> None:
    training(harness)
    for kind in ("adapter", "log", "weights", "dataset_version"):
        assert put(harness, kind.encode(), kind) == 403
        assert registered(harness, kind.encode()) is None
    with harness.sessions() as session:
        refused = session.scalars(select(AuditEvent).where(AuditEvent.action == "join_token.refused")).all()
        assert refused and refused[0].detail["kind"] == "adapter"


def test_a_worker_uploads_only_the_kinds_its_job_produces(harness: Harness) -> None:
    lease = training(harness)["token"]
    assert put(harness, b"an adapter", "adapter", lease) == 200
    assert put(harness, b"a log", "log", lease) == 200
    for kind in ("weights", "dataset_version", "golden_set", "source", "export"):
        assert put(harness, kind.encode(), kind, lease) == 403, kind
        assert registered(harness, kind.encode()) is None
    assert put(harness, b"an adapter", "adapter", lease, **{"X-Artifact-Replace": "1"}) == 403


def test_a_scoring_job_uploads_only_its_log(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    lease = claimed(harness, "eval")["token"]
    assert put(harness, b"an adapter", "adapter", lease) == 403
    assert put(harness, b"a log", "log", lease) == 200


def test_a_lease_counts_only_in_its_own_pool(harness: Harness) -> None:
    lease = training(harness)["token"]
    assert put(harness, b"an adapter", "adapter", lease, pool=OTHER) == 403


def test_a_job_completes_only_with_outputs_of_the_kind_it_produces(harness: Harness) -> None:
    claim = training(harness)
    lease = claim["token"]
    data_version = claim["params"]["dataset_version"]["id"]
    assert put(harness, b"a log", "log", lease) == 200
    log = hashlib.sha256(b"a log").hexdigest()
    headers = {"Authorization": f"Bearer {harness.join_token(RACK)}"}
    path = f"/internal/worker/jobs/{claim['job_id']}/complete"
    for outputs, logged in (({"adapter": data_version}, None), ({"adapter": log}, None), ({}, data_version)):
        body = {"token": lease, "result": {"summary": {}}, "outputs": outputs, "log": logged}
        assert harness.client.post(path, json=body, headers=headers).status_code == 403
    assert put(harness, b"an adapter", "adapter", lease) == 200
    adapter = hashlib.sha256(b"an adapter").hexdigest()
    body = {"token": lease, "result": {"summary": {}}, "outputs": {"adapter": adapter}, "log": log}
    assert harness.client.post(path, json=body, headers=headers).status_code == 204


def test_the_coordinators_own_worker_keeps_uploading_as_before(harness: Harness) -> None:
    assert harness.upload(b"local log", "log", "file", "log.txt")
