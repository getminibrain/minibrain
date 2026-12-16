import stat
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from minibrain.auth import join_requests
from minibrain.auth.join_requests import PER_ADDRESS
from minibrain.auth.roles import Role
from minibrain.joining import Approval, Asked, JoinRefused, approval_path, ask, save, saved, wait
from minibrain.registry.compute import FORGET_NODES, forget_stale
from minibrain.registry.models import AuditEvent, JoinRequest, Node, now
from tests.conftest import ADMIN_EMAIL, Harness
from tests.placed import place_trial
from tests.test_accounts import csrf
from tests.test_join_tokens import TOKENS, announce, bearer, engine_token_for, register
from tests.test_teardown import BASE

REQUESTS = "/api/compute/join-requests"
HOST = "gpu-a10-3"
HARDWARE = {
    "host": HOST,
    "system": "Linux",
    "arch": "x86_64",
    "cpu_count": 32,
    "ram_bytes": 256 * 1024**3,
    "accelerator": "cuda",
    "accelerator_name": "NVIDIA A10",
    "gpus": [{"name": "NVIDIA A10", "memory_bytes": 24 * 1024**3}],
    "versions": {"torch": "2.9"},
}
COORDINATOR = "http://testserver"


def asked(harness: Harness, pool: str | None = "gpu", host: str = HOST) -> Asked:
    return ask(harness.client, host, HARDWARE | {"host": host}, pool)


def waiting(harness: Harness) -> list[dict[str, Any]]:
    response = harness.client.get(REQUESTS)
    assert response.status_code == 200, response.text
    return response.json()


def state(harness: Harness, request: Asked) -> Any:
    return harness.client.get("/internal/join/requests/self", headers=bearer(request.key))


def approve(harness: Harness, request_id: int, pool: str = "gpu") -> Any:
    return harness.client.post(f"{REQUESTS}/{request_id}/approve", json={"pool": pool})


def approved(harness: Harness, pool: str = "gpu", approve_in: str | None = None) -> Approval:
    request = asked(harness, pool)
    assert approve(harness, waiting(harness)[0]["id"], approve_in or pool).status_code == 204
    found = wait(harness.client, COORDINATOR, request, threading.Event(), poll=0)
    assert found is not None
    return found


def actions(harness: Harness, code: str) -> list[str]:
    with harness.sessions() as session:
        found = select(AuditEvent).where(AuditEvent.target == code).order_by(AuditEvent.id)
        return [event.action for event in session.scalars(found)]


def test_an_approved_machine_joins_the_pool_the_admin_picked(harness: Harness) -> None:
    request = asked(harness)
    assert len(request.code) == 6 and request.key.startswith("mbr_")
    listed = waiting(harness)
    assert [(item["code"], item["host"], item["pool"]) for item in listed] == [(request.code, HOST, "gpu")]
    assert listed[0]["hardware"]["gpus"] == [{"name": "NVIDIA A10", "memory_bytes": 24 * 1024**3}]
    assert "versions" not in listed[0]["hardware"]
    pending = {"state": "pending", "code": request.code, "pool": None, "credential": None}
    assert state(harness, request).json() == pending
    assert register(harness, request.key, "gpu", HOST).status_code == 401
    assert approve(harness, listed[0]["id"], "rack").status_code == 204
    assert waiting(harness) == []
    found = wait(harness.client, COORDINATOR, request, threading.Event(), poll=0)
    assert found is not None and found.pool == "rack" and found.credential.startswith("mbm_")
    again = state(harness, request)
    assert again.status_code == 410
    assert register(harness, found.credential, "rack", HOST).status_code == 200
    other_pool = register(harness, found.credential, "gpu", HOST)
    assert other_pool.status_code == 403 and "pool rack only" in other_pool.json()["detail"]
    other_host = register(harness, found.credential, "rack", "elsewhere")
    assert other_host.status_code == 403 and f"for {HOST} only" in other_host.json()["detail"]
    place_trial(harness, BASE, "rack")
    engine = engine_token_for(harness, found.credential, "rack", HOST)
    assert engine.startswith("engine.m") and announce(harness, engine, "rack", HOST).status_code == 200
    assert announce(harness, found.credential, "rack", HOST).status_code == 200
    for token in (engine, found.credential):
        elsewhere = announce(harness, token, "rack", "gpu-a10-4", "e2")
        assert elsewhere.status_code == 403 and f"for {HOST} only" in elsewhere.json()["detail"]
    assert actions(harness, request.code)[:2] == ["join_request.create", "join_request.approve"]
    with harness.sessions() as session:
        row = session.scalars(select(JoinRequest)).one()
        assert request.key not in row.digest and found.credential not in (row.credential_digest or "")


def test_two_collects_at_once_hand_out_one_credential(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    request = asked(harness)
    assert approve(harness, waiting(harness)[0]["id"]).status_code == 204
    found_first = join_requests.by_key
    answers: list[join_requests.Answer] = []

    def raced(session: Session, raw: str) -> JoinRequest | None:
        row = found_first(session, raw)
        if not answers:
            monkeypatch.setattr(join_requests, "by_key", found_first)
            with harness.sessions() as other:
                answers.append(join_requests.collect(other, raw))
                other.commit()
        return row

    monkeypatch.setattr(join_requests, "by_key", raced)
    with harness.sessions() as session, pytest.raises(HTTPException) as late:
        join_requests.collect(session, request.key)
    assert late.value.status_code == 410
    with harness.sessions() as session:
        row = session.scalars(select(JoinRequest)).one()
    assert answers[0].credential is not None and row.credential_digest == join_requests.token_digest(
        answers[0].credential
    )


def test_approve_and_deny_answer_204_with_no_body_for_the_ui_to_read(harness: Harness) -> None:
    asked(harness)
    asked(harness, host="gpu-a10-4")
    first, second = (item["id"] for item in waiting(harness))
    approved = approve(harness, first)
    denied = harness.client.post(f"{REQUESTS}/{second}/deny")
    assert [(item.status_code, item.content) for item in (approved, denied)] == [(204, b""), (204, b"")]
    assert waiting(harness) == []


def test_a_denied_machine_gets_nothing(harness: Harness) -> None:
    request = asked(harness)
    request_id = waiting(harness)[0]["id"]
    assert harness.client.post(f"{REQUESTS}/{request_id}/deny").status_code == 204
    assert harness.client.post(f"{REQUESTS}/{request_id}/deny").status_code == 404
    assert approve(harness, request_id).status_code == 404
    with pytest.raises(JoinRefused, match="denied"):
        wait(harness.client, COORDINATOR, request, threading.Event(), poll=0)
    assert waiting(harness) == []
    assert actions(harness, request.code) == ["join_request.create", "join_request.deny"]


def test_requests_expire_after_an_hour(harness: Harness) -> None:
    request = asked(harness)
    request_id = waiting(harness)[0]["id"]
    with harness.sessions() as session:
        row = session.get(JoinRequest, request_id)
        assert row is not None
        row.expires_at = now() - timedelta(minutes=1)
        session.commit()
    assert waiting(harness) == []
    assert approve(harness, request_id).status_code == 409
    with pytest.raises(JoinRefused, match="within an hour"):
        wait(harness.client, COORDINATOR, request, threading.Event(), poll=0)


def test_removing_an_approved_machine_revokes_it(harness: Harness) -> None:
    found = approved(harness)
    engine = engine_token_for(harness, found.credential, "gpu", HOST)
    assert register(harness, found.credential, "gpu", HOST).status_code == 200
    issue = harness.client.post(TOKENS, json={"pool": "gpu"})
    assert issue.status_code == 201 and register(harness, found.credential, "gpu", HOST).status_code == 200
    machine = f"/api/compute/pools/gpu/machines/{HOST}"
    assert harness.client.post(f"{machine}/drain").status_code == 204
    assert harness.client.delete(machine).status_code == 204
    refused = register(harness, found.credential, "gpu", HOST)
    assert refused.status_code == 401 and "removed this machine" in refused.json()["detail"]
    gone = announce(harness, engine, "gpu")
    assert gone.status_code == 401 and "approval behind this engine token was revoked" in gone.text


def test_an_approved_machine_stays_listed_while_offline_so_removing_it_can_revoke_it(harness: Harness) -> None:
    found = approved(harness)
    assert register(harness, found.credential, "gpu", HOST).status_code == 200
    token = harness.client.post(TOKENS, json={"pool": "gpu"}).json()["secret"]
    assert register(harness, token, "gpu", "gpu-a10-9").status_code == 200
    with harness.sessions() as session:
        for node in session.scalars(select(Node)):
            node.seen_at = now() - FORGET_NODES - timedelta(minutes=1)
        session.commit()
        forget_stale(session)
        session.commit()
        kept = {(node.pool, node.host) for node in session.scalars(select(Node))}
    assert ("gpu", HOST) in kept and ("gpu", "gpu-a10-9") not in kept
    machine = f"/api/compute/pools/gpu/machines/{HOST}"
    assert harness.client.delete(machine).status_code == 204
    refused = register(harness, found.credential, "gpu", HOST)
    assert refused.status_code == 401 and "removed this machine" in refused.json()["detail"]


def machines(harness: Harness, pool: str = "gpu") -> dict[str, dict[str, Any]]:
    found = {item["name"]: item for item in harness.client.get("/api/compute/pools").json()}
    return {node["host"]: node for node in found[pool]["nodes"]}


def approval_event(harness: Harness) -> AuditEvent:
    with harness.sessions() as session:
        query = select(AuditEvent).where(AuditEvent.action == "join_request.approve").order_by(AuditEvent.id.desc())
        return session.scalars(query.limit(1)).one()


def test_a_machine_shows_who_approved_it_from_the_audit_log(harness: Harness) -> None:
    found = approved(harness)
    assert register(harness, found.credential, "gpu", HOST).status_code == 200
    token = harness.client.post(TOKENS, json={"pool": "gpu"}).json()["secret"]
    assert register(harness, token, "gpu", "gpu-a10-9").status_code == 200
    event = approval_event(harness)
    shown = machines(harness)
    assert shown[HOST]["joined"] == "approval"
    assert shown[HOST]["approval"] == {
        "event_id": event.id,
        "code": event.target,
        "actor": ADMIN_EMAIL,
        "actor_name": "Admin",
        "at": event.at.isoformat().replace("+00:00", "Z"),
    }
    assert (shown["gpu-a10-9"]["joined"], shown["gpu-a10-9"]["approval"]) == ("token", None)
    viewer = harness.person(Role.VIEWER)
    seen = {item["name"]: item for item in viewer.get("/api/compute/pools").json()}["gpu"]["nodes"]
    assert next(node for node in seen if node["host"] == HOST)["approval"]["actor_name"] == "Admin"


def test_a_new_approval_replaces_the_old_and_a_pruned_one_leaves_only_the_join(harness: Harness) -> None:
    approved(harness)
    first = approval_event(harness)
    again = approved(harness)
    assert register(harness, again.credential, "gpu", HOST).status_code == 200
    latest = approval_event(harness)
    assert latest.id != first.id and machines(harness)[HOST]["approval"]["event_id"] == latest.id
    with harness.sessions() as session:
        session.execute(delete(AuditEvent).where(AuditEvent.action == "join_request.approve"))
        session.commit()
    assert (machines(harness)[HOST]["joined"], machines(harness)[HOST]["approval"]) == ("approval", None)


def test_requests_are_rate_limited_by_address_and_superseded_by_host(harness: Harness) -> None:
    first = asked(harness, host="box-0")
    asked(harness, host="box-0")
    assert [item["host"] for item in waiting(harness)] == ["box-0"]
    with pytest.raises(JoinRefused, match="no such join request"):
        wait(harness.client, COORDINATOR, first, threading.Event(), poll=0)
    for number in range(1, PER_ADDRESS):
        asked(harness, host=f"box-{number}")
    for _ in range(3):
        with pytest.raises(JoinRefused, match="already wait for approval"):
            asked(harness, host="one-too-many")
    assert actions(harness, "join requests") == ["join_request.refused"]


def test_join_requests_check_their_input(harness: Harness) -> None:
    short = harness.client.post("/internal/join/requests", json={"host": HOST}, headers=bearer("mbr_short"))
    assert short.status_code == 401
    with pytest.raises(JoinRefused, match="local pool"):
        asked(harness, "local")
    assert harness.client.get("/internal/join/requests/self", headers=bearer("mbr_" + "x" * 43)).status_code == 404
    builder = harness.person(Role.BUILDER)
    assert builder.get(REQUESTS).status_code == 403
    assert builder.post(f"{REQUESTS}/1/approve", json={"pool": "gpu"}, headers=csrf(builder)).status_code == 403


def test_the_approval_is_kept_for_the_next_start(tmp_path: Path) -> None:
    held = Approval("http://coordinator:8000/", "gpu", "mbm_secret")
    save(tmp_path, held)
    assert stat.S_IMODE(approval_path(tmp_path).stat().st_mode) == 0o600
    assert saved(tmp_path, "http://coordinator:8000") == held
    assert saved(tmp_path, "http://other:8000") is None
