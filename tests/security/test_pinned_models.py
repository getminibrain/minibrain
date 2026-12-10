import itertools
from dataclasses import replace
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.models.trial_placements import trials
from minibrain.registry.models import Worker, now
from minibrain.serve.engines import DemandBackend, Demanded
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, join
from tests.test_flow import SLUG, bearer
from tests.test_full_weights import full_version_ready, promote
from tests.test_local_engines import standalone
from tests.test_training_methods import ready_baseline

SECURE = "secure"
ELSEWHERE = "rack"


def two_full_versions(harness: Harness) -> tuple[int, int]:
    standalone(harness)
    ready_baseline(harness)
    first = full_version_ready(harness)
    return first, full_version_ready(harness)


def deployed(harness: Harness, number: int, pool: str | None) -> None:
    join(harness, SECURE, replace(RACK, host="gpu-secure"))
    promote(harness, number)
    assert deploy(harness, pool).status_code == 200
    join(harness, ELSEWHERE, replace(RACK, host="gpu-rack"))


def ask(harness: Harness, key: str, pool: str | None = None) -> dict[str, Any]:
    body = {"base": key, "pool": pool}
    reply = harness.client.post("/internal/gateway/demand", json=body, headers=harness.gateway_headers)
    assert reply.status_code == 200, reply.text
    return reply.json()


def placed(harness: Harness) -> dict[str, str]:
    with harness.sessions() as session:
        return trials(session)


def route_pools(harness: Harness) -> dict[str, str | None]:
    config = harness.app.state.gateway_config.rebuild()
    return {name: route.pool for name, route in config.routes.items()}


def test_trying_a_version_of_a_pinned_model_places_it_only_in_its_pool(harness: Harness) -> None:
    first, second = two_full_versions(harness)
    deployed(harness, first, SECURE)
    key = f"{SLUG}@{second}"
    pools = route_pools(harness)
    assert pools[SLUG] == SECURE and pools[key] == SECURE and pools[f"{SLUG}@0"] == SECURE
    body = {"model": key, "messages": [{"role": "user", "content": "hi"}]}
    assert harness.person(Role.VIEWER).post("/api/playground/chat/completions", json=body).status_code == 200
    assert ask(harness, key)["starts"] is True
    assert placed(harness) == {key: SECURE}
    assert ask(harness, key, pools[key])["starts"] is True and placed(harness) == {key: SECURE}


def gone(harness: Harness, pool: str) -> None:
    with harness.sessions() as session:
        for worker in session.scalars(select(Worker).where(Worker.pool == pool)):
            worker.seen_at = now() - timedelta(days=1)
        session.commit()


def test_a_pinned_models_version_waits_in_its_pool_and_never_falls_back(harness: Harness) -> None:
    first, second = two_full_versions(harness)
    deployed(harness, first, SECURE)
    gone(harness, SECURE)
    key = f"{SLUG}@{second}"
    answered = ask(harness, key)
    assert answered["starts"] is False and f"pool {SECURE}" in answered["reason"]
    assert placed(harness) == {key: SECURE}


def test_a_model_on_automatic_or_not_deployed_has_no_pin(harness: Harness) -> None:
    first, second = two_full_versions(harness)
    key = f"{SLUG}@{second}"
    assert route_pools(harness)[key] is None
    deployed(harness, first, "auto")
    pools = route_pools(harness)
    assert pools[SLUG] == SECURE and pools[key] is None
    assert ask(harness, key)["starts"] is True and key in placed(harness)


def test_an_app_key_calling_a_version_route_of_a_pinned_model_starts_it_only_in_its_pool(harness: Harness) -> None:
    first, second = two_full_versions(harness)
    deployed(harness, first, SECURE)
    gone(harness, SECURE)
    key = f"{SLUG}@{second}"
    config = harness.app.state.gateway_config.rebuild()
    route = config.routes[key]
    asked: list[tuple[str, str | None]] = []

    def demand(base: str, pool: str | None) -> Demanded:
        asked.append((base, pool))
        found = ask(harness, base, pool)
        return Demanded(bool(found["starts"]), found.get("reason"))

    ticks = itertools.count()
    backend = DemandBackend(
        lambda: config.engines, "t", demand, clock=lambda: 30.0 * next(ticks), sleep=lambda _seconds: None
    )
    harness.use_backend(backend)
    body = {"model": key, "messages": [{"role": "user", "content": "hi"}]}
    reply = harness.client.post("/v1/chat/completions", headers=bearer(harness), json=body)
    assert reply.status_code == 503 and f"no engine serves {key}" in reply.text and SECURE not in reply.text
    assert route.pool == SECURE and asked and all(pool == SECURE for _, pool in asked)
    assert placed(harness) == {key: SECURE}


def placement(harness: Harness) -> dict[str, Any]:
    return harness.client.get(f"/api/models/{SLUG}/placement").json()


def test_a_pin_follows_the_pool_picked_and_automatic_removes_it(harness: Harness) -> None:
    first, second = two_full_versions(harness)
    deployed(harness, first, "auto")
    key = f"{SLUG}@{second}"
    chosen = route_pools(harness)[SLUG]
    assert chosen is not None and route_pools(harness)[key] is None and placement(harness)["pinned"] is False
    assert deploy(harness, chosen).status_code == 200
    assert route_pools(harness)[key] == chosen and placement(harness)["pinned"] is True
    assert deploy(harness, "auto").status_code == 200
    assert route_pools(harness)[key] is None and route_pools(harness)[SLUG] == chosen
    assert placement(harness)["pinned"] is False
    assert deploy(harness, "auto").status_code == 200 and route_pools(harness)[SLUG] == chosen
