import pytest

from minibrain.auth.engine_calls import call_token, presents
from tests.conftest import Harness
from tests.test_join_requests import HOST, approved

POOL = "gpu"
BASES = "/internal/gateway/bases"
MACHINE = f"/api/compute/pools/{POOL}/machines/{HOST}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def engine_of(harness: Harness, credential: str, pool: str = POOL, host: str = HOST) -> str:
    worker = {"id": f"w-{pool}", "host": host, "kinds": ["train"], "pool": pool}
    checked = harness.client.post("/internal/worker/check-in", json={"worker": worker}, headers=bearer(credential))
    assert checked.status_code == 200, checked.text
    return checked.json()["engine_token"]


def forgeries(token: str) -> list[str]:
    head, _, signature = token.rpartition(".")
    prefix, source, pool = head.split(".", 2)
    kind, number = source[:1], source[1:]
    other_kind = "m" if kind == "t" else "t"
    return [
        f"{prefix}.{source}.lab.{signature}",
        f"{prefix}.{kind}{int(number) + 1}.{pool}.{signature}",
        f"{prefix}.{other_kind}{number}.{pool}.{signature}",
        f"{head}.{signature[:-1]}",
        f"{head}.{signature.upper()}",
        f"{head}.",
        f"{head}.{signature}.{signature}",
        f"{prefix}.{kind}{chr(0x661)}.{pool}.{signature}",
        f"{prefix}.{kind}-{number}.{pool}.{signature}",
        f"{prefix}..{pool}.{signature}",
        token.removeprefix(f"{prefix}."),
    ]


def test_an_engine_token_changed_in_any_part_is_refused(harness: Harness) -> None:
    token = engine_of(harness, harness.join_token(POOL))
    assert harness.client.get(BASES, headers=bearer(token)).status_code == 200
    for forged in forgeries(token):
        answer = harness.client.get(BASES, headers={b"Authorization": f"Bearer {forged}".encode()})
        assert answer.status_code == 401, (forged, answer.text)


def test_rotating_a_pools_join_token_ends_the_engine_tokens_it_gave(harness: Harness) -> None:
    token = engine_of(harness, harness.join_token(POOL))
    assert harness.client.get(BASES, headers=bearer(token)).status_code == 200
    harness.client.post("/api/compute/join-tokens", json={"pool": POOL}).raise_for_status()
    answer = harness.client.get(BASES, headers=bearer(token))
    assert answer.status_code == 401 and "was revoked" in answer.json()["detail"]


def test_removing_an_approved_machine_ends_its_credential_and_engine_token(harness: Harness) -> None:
    approval = approved(harness, pool=POOL)
    token = engine_of(harness, approval.credential)
    assert harness.client.get(BASES, headers=bearer(token)).status_code == 200
    assert harness.client.post(f"{MACHINE}/drain").status_code == 204
    assert harness.client.delete(MACHINE).status_code == 204
    for credential in (token, approval.credential):
        assert harness.client.get(BASES, headers=bearer(credential)).status_code == 401
        worker = {"id": "w-gone", "host": HOST, "kinds": ["train"], "pool": POOL}
        checked = harness.client.post("/internal/worker/check-in", json={"worker": worker}, headers=bearer(credential))
        assert checked.status_code == 401, checked.text


@pytest.mark.parametrize("given", ["", "mbj_", "mbj_" + "A" * 43, "Basic bWI6", "engine.", "engine.t1.gpu."])
def test_a_made_up_join_or_engine_token_is_refused_everywhere_machines_call(harness: Harness, given: str) -> None:
    worker = {"id": "w-x", "host": "x", "kinds": ["train"], "pool": POOL}
    headers = {"Authorization": given if given.startswith("Basic") else f"Bearer {given}"}
    assert harness.client.post("/internal/worker/check-in", json={"worker": worker}, headers=headers).status_code in (
        401,
        403,
    )
    assert harness.client.get(BASES, headers=headers).status_code in (401, 403)


def test_a_call_token_opens_only_its_own_pools_engines() -> None:
    gateway = "g" * 43
    rack = call_token(gateway, "rack")
    assert presents(f"Bearer {rack}", rack)
    assert not presents(f"Bearer {call_token(gateway, 'lab')}", rack)
    assert not presents(f"Bearer {call_token('h' * 43, 'rack')}", rack)
    for near in (rack[:-1], rack.upper(), f"{rack} x", ""):
        assert not presents(f"Bearer {near}", rack), near
    assert not presents(f"Basic {rack}", rack)
