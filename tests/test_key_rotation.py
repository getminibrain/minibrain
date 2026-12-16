import argparse
import ast
import base64
import hashlib
import io
import os
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from fsspec.implementations.memory import MemoryFileSystem
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from minibrain import object_store, shared_secrets
from minibrain.artifacts import ArtifactStore
from minibrain.connections import vault
from minibrain.connections.store import context as connection_context
from minibrain.data.shared import seal_header
from minibrain.encryption import commands, envelope, keys, rekey, secrets
from minibrain.encryption.envelope import HEADER
from minibrain.encryption.providers import LocalKeys
from minibrain.references.store import context as reference_context
from minibrain.references.store import key_of
from minibrain.registry import playground_sessions
from minibrain.registry.files import store_for
from minibrain.registry.models import (
    AuditEvent,
    Base,
    Connection,
    PlaygroundSession,
    ReferenceModel,
    Setting,
    Source,
    User,
)
from minibrain.registry.settings_store import read, write
from tests.conftest import Harness, stored_bytes, tickets_csv


def plain_store(harness: Harness) -> ArtifactStore:
    store = store_for(harness.settings)
    return ArtifactStore(store.root, store.cache)


def newest_key(path: Path) -> str:
    return header_key(path.read_bytes())


def header_key(blob: bytes) -> str:
    return envelope.parse_header(blob[:HEADER]).newest.wrapped.key


def run(harness: Harness, plan: rekey.Plan) -> rekey.Tally:
    with harness.sessions() as session:
        tally = rekey.run_pass(session, store_for(harness.settings), keys.keys_for(harness.settings), plan)
        session.commit()
    return tally


def test_encrypt_existing_seals_old_files_in_place_and_drops_plain_copies(harness: Harness) -> None:
    store = store_for(harness.settings)
    old = plain_store(harness)
    payloads = [b"plain dataset rows " * 5000, b"", tickets_csv(30)]
    ids = [old.put_stream(io.BytesIO(payload)).id for payload in payloads]
    damaged = hashlib.sha256(b"something else").hexdigest()
    (store.root / damaged[:2]).mkdir(parents=True, exist_ok=True)
    (store.root / damaged[:2] / damaged).write_bytes(b"not what the name says")
    staged = harness.settings.home / "staging" / "abc.csv" / "staging.duckdb"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"plain staging database")
    (staged.parent / "staging.duckdb.wal").write_bytes(b"plain wal")
    cached = store.cache / ids[0]
    cached.mkdir(parents=True)
    (cached / "dataset_version.parquet").write_bytes(payloads[0])
    before = run(harness, rekey.Plan())
    assert (before.plain, before.damaged) == (5, 0)
    tally = run(harness, rekey.Plan(encrypt=True))
    assert (tally.encrypted, tally.damaged, tally.removed) == (4, 1, 2)
    assert damaged in tally.problems[0]
    for artifact_id, payload in zip(ids, payloads, strict=True):
        assert envelope.is_sealed(store.path(artifact_id).read_bytes())
        with store.open(artifact_id) as stream:
            assert stream.read() == payload
    assert (store.root / damaged[:2] / damaged).read_bytes() == b"not what the name says"
    assert envelope.is_sealed(staged.read_bytes()) and not (staged.parent / "staging.duckdb.wal").exists()
    with store.open_staged("abc.csv/staging.duckdb") as stream:
        assert stream.read() == b"plain staging database"
    assert not cached.exists()
    again = run(harness, rekey.Plan(encrypt=True))
    assert (again.encrypted, again.current, again.plain) == (0, 4, 0)


@pytest.mark.both_stores
def test_rotation_rewraps_every_header_and_leaves_the_bodies_alone(harness: Harness) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(3 * (1 << 20) + 5)
    first = store.put_stream(io.BytesIO(payload)).id
    second = store.put_stream(io.BytesIO(b"small")).id
    body = stored_bytes(store, first)[HEADER:]
    service = keys.keys_for(harness.settings)
    old = service.target().current()
    with harness.sessions() as session:
        before, after, note = rekey.rotate_key(session, service, "tester")
        session.commit()
    assert (before, note) == (old, "") and after != old
    with store.open(first) as stream:
        assert stream.read() == payload
    tally = run(harness, rekey.Plan(rewrap=True))
    assert (tally.rewrapped, tally.older, tally.current) == (2, 0, 2)
    assert stored_bytes(store, first)[HEADER:] == body
    assert header_key(stored_bytes(store, first)) == after == header_key(stored_bytes(store, second))
    ring = LocalKeys(keys.key_file(harness.settings), may_create=False)
    assert ring.known() == [old, after]
    with harness.sessions() as session:
        assert rekey.retire_unused(session, service, tally, rekey.GRACE, "tester") == []
        assert rekey.retire_unused(session, service, tally, timedelta(0), "tester") == [f"local:{old}"]
        session.commit()
        retired = [item for item in keys.records_of(session) if item.get("retired_at")]
        actions = [event.action for event in session.scalars(select(AuditEvent))]
    assert [item["key"] for item in retired] == [old]
    assert {"encryption.rotate", "encryption.retire"} <= set(actions)
    assert ring.known() == [after]
    with store.open(first) as stream:
        assert stream.read() == payload


@pytest.mark.both_stores
def test_rotation_sends_only_the_header_of_a_large_object(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(13 * (1 << 20) + 7)
    artifact_id = store.put_stream(io.BytesIO(payload)).id
    body = stored_bytes(store, artifact_id)[HEADER:]
    service = keys.keys_for(harness.settings)
    with harness.sessions() as session:
        _, after, _ = rekey.rotate_key(session, service, "tester")
        session.commit()
    calls: list[tuple[str, int]] = []
    bucket = store.remote
    if bucket is not None:
        assert isinstance(bucket, object_store.BucketBlobs)
        monkeypatch.setattr(object_store, "COPY_PART", 5 * (1 << 20))
        filesystem = bucket.fs
        call = filesystem.call_s3

        def counted(method: str, *args: object, **kwargs: object) -> object:
            sent = kwargs.get("Body")
            calls.append((method, len(sent) if isinstance(sent, bytes) else 0))
            return call(method, *args, **kwargs)

        monkeypatch.setattr(filesystem, "call_s3", counted)
        monkeypatch.setattr(bucket, "replace", lambda *_args: pytest.fail("the bucket object was sent whole"))
    tally = run(harness, rekey.Plan(rewrap=True))
    assert (tally.rewrapped, tally.older) == (1, 0)
    assert stored_bytes(store, artifact_id)[HEADER:] == body
    assert header_key(stored_bytes(store, artifact_id)) == after
    with store.open(artifact_id) as stream:
        assert stream.read() == payload
    if bucket is not None:
        sent = [(method, size) for method, size in calls if method != "head_object"]
        assert sent == [
            ("create_multipart_upload", 0),
            ("upload_part", object_store.FIRST_PART),
            ("upload_part_copy", 0),
            ("upload_part_copy", 0),
            ("complete_multipart_upload", 0),
        ]


def test_a_mounted_key_rotates_by_adding_a_line(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mounted = tmp_path / "run" / "master.key"
    mounted.parent.mkdir()
    first_key = base64.b64encode(os.urandom(32)).decode()
    mounted.write_text(first_key + "\n")
    monkeypatch.setenv(keys.KEY_ENV, str(mounted))
    with harness.sessions() as session:
        session.execute(delete(Setting).where(Setting.key.startswith(shared_secrets.PREFIX)))
        session.commit()
    service = keys.Keys(harness.settings)
    service.attach(harness.sessions)
    store = ArtifactStore(harness.settings.home / "mounted", harness.settings.home / "mounted-cache", service)
    stored = store.put_stream(io.BytesIO(b"rows")).id
    old = newest_key(store.path(stored))
    with harness.sessions() as session:
        before, after, note = rekey.rotate_key(session, service, "tester")
        session.commit()
    assert before == after == old and "add a new key" in note
    mounted.write_text(first_key + "\n" + base64.b64encode(os.urandom(32)).decode() + "\n")
    with harness.sessions() as session:
        tally = rekey.run_pass(session, store, service, rekey.Plan(rewrap=True))
        assert f"local:{old}" in rekey.retire_unused(session, service, tally, timedelta(0), "tester")
    assert tally.rewrapped == 1 and newest_key(store.path(stored)) != old
    assert len(mounted.read_text().split()) == 2
    with store.open(stored) as stream:
        assert stream.read() == b"rows"


def test_the_bucket_is_encrypted_and_rotated_in_place(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    filesystem = MemoryFileSystem()
    MemoryFileSystem.store.clear()
    monkeypatch.setitem(object_store.FILESYSTEMS, object_store.S3, lambda _config, _secret: filesystem)
    body = {
        "kind": "s3",
        "endpoint": "https://minio.internal:9000",
        "bucket": "ml-artifacts",
        "prefix": "",
        "region": "",
        "access_key": "AKIAEXAMPLE",
        "secret": "not-a-real-secret",
    }
    assert harness.client.put("/api/settings/storage", json=body).status_code == 200
    plain = tickets_csv(40)
    artifact_id = hashlib.sha256(plain).hexdigest()
    key = f"ml-artifacts/artifacts/{artifact_id[:2]}/{artifact_id}"
    filesystem.pipe_file(key, plain)
    tally = run(harness, rekey.Plan(encrypt=True))
    assert tally.encrypted == 1 and envelope.is_sealed(filesystem.cat_file(key))
    service = keys.keys_for(harness.settings)
    with harness.sessions() as session:
        _, after, _ = rekey.rotate_key(session, service, "tester")
        session.commit()
    rotated = run(harness, rekey.Plan(rewrap=True))
    assert rotated.rewrapped == 1
    assert envelope.parse_header(filesystem.cat_file(key)[:HEADER]).newest.wrapped.key == after
    with store_for(harness.settings).open(artifact_id) as stream:
        assert stream.read() == plain
    MemoryFileSystem.store.clear()


def test_the_leader_runs_requested_passes_and_records_them(harness: Harness) -> None:
    old = plain_store(harness)
    stored = old.put_stream(io.BytesIO(b"old rows")).id
    with harness.sessions() as session:
        task = rekey.request(session, rekey.ENCRYPT, "admin@example.com")
        session.commit()
        with pytest.raises(keys.EncryptionError, match="already queued"):
            rekey.request(session, rekey.CHECK, "admin@example.com")
    store = store_for(harness.settings)
    tally = rekey.execute(harness.sessions, store, keys.keys_for(harness.settings), task)
    assert tally.encrypted == 1 and envelope.is_sealed(store.path(stored).read_bytes())
    with harness.sessions() as session:
        finished = read(session, rekey.TASK)
        last = read(session, rekey.LAST)
        events = [event for event in session.scalars(select(AuditEvent)) if event.action.startswith("encryption.")]
    assert finished["state"] == rekey.DONE and last["tally"]["encrypted"] == 1
    assert [(event.action, event.actor) for event in events] == [("encryption.encrypt_existing", "admin@example.com")]


def test_a_command_line_pass_never_runs_beside_the_leaders(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_HOME", str(harness.settings.home))
    rotate = argparse.Namespace(action="rotate", retire_now=False, json=False)
    with harness.sessions() as session:
        rekey.request(session, rekey.CHECK, "admin@example.com")
        session.commit()
    with pytest.raises(SystemExit, match="a check pass is already queued"):
        commands.run(rotate)
    rekey.update_task(harness.sessions, state=rekey.DONE)
    seen: list[object] = []
    real_pass = rekey.run_pass

    def watched(
        session: Session, store: ArtifactStore, found: keys.Keys, plan: rekey.Plan, progress: object = None
    ) -> rekey.Tally:
        seen.append(rekey.pending(harness.sessions))
        with harness.sessions() as other, pytest.raises(keys.EncryptionError, match="already running"):
            rekey.request(other, rekey.ENCRYPT, "admin@example.com")
        return real_pass(session, store, found, plan)

    monkeypatch.setattr(commands, "run_pass", watched)
    commands.run(rotate)
    assert seen == [None]
    with harness.sessions() as session:
        finished = read(session, rekey.TASK)
    assert (finished["kind"], finished["state"], finished["runner"]) == (rekey.ROTATE, rekey.DONE, rekey.COMMAND_LINE)


def test_a_command_line_pass_that_stopped_beating_frees_the_slot(harness: Harness) -> None:
    stale = (rekey.now() - rekey.ABANDONED - timedelta(minutes=1)).isoformat()
    with harness.sessions() as session:
        task = {"kind": rekey.ROTATE, "state": rekey.RUNNING, "runner": rekey.COMMAND_LINE, "beat_at": stale}
        write(session, rekey.TASK, task)
        session.commit()
    assert rekey.pending(harness.sessions) is None
    with harness.sessions() as session:
        assert read(session, rekey.TASK)["state"] == rekey.FAILED
        assert rekey.request(session, rekey.CHECK, "admin@example.com")["state"] == rekey.QUEUED


def test_settings_show_the_key_counts_and_queue_passes(harness: Harness) -> None:
    old = plain_store(harness)
    old.put_stream(io.BytesIO(b"old rows"))
    queued = harness.client.post("/api/settings/encryption/tasks", json={"kind": "encrypt"})
    assert queued.status_code == 200, queued.text
    assert queued.json()["task"]["state"] == rekey.QUEUED
    assert harness.client.post("/api/settings/encryption/tasks", json={"kind": "check"}).status_code == 422
    task = rekey.pending(harness.sessions)
    assert task is not None
    rekey.execute(harness.sessions, store_for(harness.settings), keys.keys_for(harness.settings), task)
    status = harness.client.get("/api/settings/encryption").json()
    assert (status["provider"], status["task"]["state"]) == ("local", rekey.DONE)
    assert (status["last"]["counts"]["encrypted"], status["last"]["counts"]["plain"]) == (1, 0)
    current = [key for key in status["keys"] if key["current"]]
    assert len(current) == 1 and current[0]["files"] == 1 + len(shared_secrets.TOKENS)
    assert current[0]["key"] == status["key"]
    assert status["fields"][0]["name"] == "encryption"


SEALERS = {"minibrain.encryption.secrets": "seal_text", "minibrain.connections.vault": "seal"}
SEALING_PLACES = {
    "minibrain.api.policies.change_policy",
    "minibrain.connections.store.create_connection",
    "minibrain.connections.store.update_connection",
    "minibrain.connections.vault.seal",
    "minibrain.data.shared.seal_header",
    "minibrain.encryption.rekey.visit_secrets",
    "minibrain.references.store.create_reference",
    "minibrain.references.store.update_reference",
    "minibrain.registry.playground_sessions.seal_state",
    "minibrain.registry.playground_sessions.seal_title",
    "minibrain.shared_secrets.sealed",
}
SEALED_COLUMNS = {
    ("connections", "secret"),
    ("sources", "secret"),
    ("reference_models", "secret"),
    ("playground_sessions", "title"),
    ("playground_sessions", "content"),
    ("app_settings", "value"),
}


def sealing_places() -> set[str]:
    package = Path(rekey.__file__).parents[1]
    found = set()
    for path in package.rglob("*.py"):
        module = ".".join(path.relative_to(package.parent).with_suffix("").parts)
        tree = ast.parse(path.read_text())
        names = {
            alias.asname or alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module in SEALERS
            for alias in node.names
            if alias.name == SEALERS[node.module]
        }
        if module in SEALERS:
            names.add(SEALERS[module])
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef):
                continue
            calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
            if any(isinstance(call.func, ast.Name) and call.func.id in names for call in calls):
                found.add(f"{module}.{function.name}")
    return found


def sealed_tokens(value: object) -> Iterator[str]:
    if isinstance(value, str) and value.startswith(f"{secrets.FORMAT}:"):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from sealed_tokens(item)
    elif isinstance(value, list):
        for item in value:
            yield from sealed_tokens(item)


def sealed_cells(harness: Harness) -> dict[tuple[str, str], list[str]]:
    found: dict[tuple[str, str], list[str]] = {}
    with harness.sessions() as session:
        for table in Base.metadata.sorted_tables:
            for row in session.execute(select(table)).mappings():
                for column, value in row.items():
                    found.setdefault((table.name, column), []).extend(sealed_tokens(value))
    return {cell: tokens for cell, tokens in found.items() if tokens}


def seed_every_sealed_column(harness: Harness) -> None:
    settings, service = harness.settings, keys.keys_for(harness.settings)
    with harness.sessions() as session:
        connection = Connection(name="warehouse", kind="postgres")
        source = Source(name="Feed", filename="feed", table_name="feed", kind="https", header_name="Authorization")
        reference = ReferenceModel(name="Hosted", provider="openai", base_url="https://api.openai.com/v1", model="m")
        chat = PlaygroundSession(user_id=session.scalars(select(User.id)).first(), model="tickets")
        session.add_all([connection, source, reference, chat])
        session.flush()
        connection.secret = vault.seal(settings, "warehouse password", connection_context(connection))
        seal_header(settings, source, "Bearer feed")
        reference.secret = vault.seal(settings, "sk-hosted", reference_context(reference))
        playground_sessions.seal_title(service, chat, "A chat")
        playground_sessions.seal_state(service, chat, {"turns": []})
        shared_secrets.store(session, settings, "smtp_password", "mail password")
        session.commit()


def test_every_sealed_column_is_resealed_by_rotation_so_retiring_the_old_key_loses_nothing(
    harness: Harness,
) -> None:
    assert sealing_places() == SEALING_PLACES, (
        "a new place seals text: reseal its column in rekey.visit_secrets, then list it in SEALING_PLACES"
    )
    seed_every_sealed_column(harness)
    assert set(sealed_cells(harness)) == SEALED_COLUMNS
    service = keys.keys_for(harness.settings)
    with harness.sessions() as session:
        old, after, _ = rekey.rotate_key(session, service, "tester")
        session.commit()
    tally = run(harness, rekey.Plan(rewrap=True))
    assert tally.problems == []
    with harness.sessions() as session:
        assert rekey.retire_unused(session, service, tally, timedelta(0), "tester") == [f"local:{old}"]
        session.commit()
    stale = {
        cell: [secrets.wrapped_of(token).key for token in tokens]
        for cell, tokens in sealed_cells(harness).items()
        if any(secrets.wrapped_of(token).key != after for token in tokens)
    }
    assert stale == {}
    with harness.sessions() as session:
        reference = session.scalars(select(ReferenceModel)).one()
        assert key_of(harness.settings, reference) == "sk-hosted"
