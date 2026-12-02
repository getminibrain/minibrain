from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from minibrain.auth.roles import Role
from minibrain.models.deployments import served_base
from minibrain.models.hardware import GIB, LOCAL_POOL
from minibrain.models.machine_metrics import MachineSample
from minibrain.notifications.pressure import ApiTimes, Limits, MainPressure
from minibrain.notifications.store import Raise, prune, raise_one
from minibrain.registry.models import EngineReplica, Model, Notification, now
from tests.conftest import Harness
from tests.test_flow import SLUG, add_version, create_with_dataset, deploy, finish
from tests.test_jobs import fail

SPACING = timedelta(seconds=15)
QUIET_DISK = 500 * GIB


class FakeClock:
    def __init__(self) -> None:
        self.moment = 1000.0

    def __call__(self) -> float:
        return self.moment


@pytest.fixture
def pressure(harness: Harness) -> Iterator[MainPressure]:
    found: MainPressure = harness.app.state.pressure
    found.free_disk = lambda: QUIET_DISK
    yield found


def sample(cpu: float, memory: float = 0.1) -> MachineSample:
    return MachineSample(cpu_percent=cpu, ram_used_bytes=int(memory * 64 * GIB), ram_total_bytes=64 * GIB)


def load(harness: Harness, node: str, start: datetime, until: datetime, cpu: float, memory: float = 0.1) -> None:
    moment = start
    while moment <= until:
        harness.app.state.machine_metrics.record(node, sample(cpu, memory), at=moment)
        moment += SPACING


def sync(harness: Harness, at: datetime | None = None) -> None:
    harness.app.state.notifier.run_once(at)


def inbox(client: TestClient, show: str = "all") -> dict[str, Any]:
    response = client.get("/api/notifications", params={"show": show})
    assert response.status_code == 200, response.text
    return response.json()


def of_kind(client: TestClient, kind: str) -> list[dict[str, Any]]:
    return [item for item in inbox(client)["items"] if item["kind"] == kind]


def rows(harness: Harness, kind: str) -> list[Notification]:
    with harness.sessions() as session:
        return list(session.scalars(select(Notification).where(Notification.kind == kind)))


def notify(harness: Harness, item: Raise, at: datetime | None = None) -> int:
    with harness.sessions() as session:
        row = raise_one(session, item, at)
        session.commit()
        return row.id


def model_problem(key: str = "problem:model_down:support-triage") -> Raise:
    return Raise(
        key=key,
        kind="model_down",
        category="models",
        tone="destructive",
        text="Support Triage v1 is live, but no engine is running it",
        href="/models/support-triage",
        action="Open model",
        needs_action=True,
        role=Role.VIEWER,
    )


def test_main_must_stay_busy_before_admins_hear_and_the_alert_clears_itself(
    harness: Harness, pressure: MainPressure
) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, pressure.node, start, start + timedelta(minutes=4), cpu=98)
    sync(harness, start + timedelta(minutes=4))
    assert of_kind(harness.client, "main_short") == []
    load(harness, pressure.node, start + timedelta(minutes=4, seconds=15), start + timedelta(minutes=7), cpu=98)
    sync(harness, start + timedelta(minutes=7))
    [alert] = of_kind(harness.client, "main_short")
    assert alert["text"] == (
        f"minibrain is short of resources: CPU 98% for 7 min on {pressure.host}. The UI and API may be slow."
    )
    assert (alert["needs_action"], alert["tone"], alert["category"]) == (True, "warning", "health")
    problems = harness.client.get("/api/problems").json()
    assert [item["text"] for item in problems if item["kind"] == "main_short"] == [
        f"{pressure.host} is short of resources: CPU 98% for 7 min; the UI and API may be slow"
    ]
    load(harness, pressure.node, start + timedelta(minutes=7, seconds=15), start + timedelta(minutes=8), cpu=20)
    sync(harness, start + timedelta(minutes=8))
    assert of_kind(harness.client, "main_short") == []
    assert [row.resolved_at is not None for row in rows(harness, "main_short")] == [True]
    assert not [item for item in harness.client.get("/api/problems").json() if item["kind"] == "main_short"]


def test_the_alert_names_every_cause_and_what_runs_on_main(harness: Harness, pressure: MainPressure) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, pressure.node, start, start + timedelta(minutes=12), cpu=95, memory=0.93)
    pressure.free_disk = lambda: 6 * GIB
    sync(harness, start + timedelta(minutes=12))
    [alert] = of_kind(harness.client, "main_short")
    assert alert["text"].startswith(
        "minibrain is short of resources: CPU 95% for 12 min, memory 93% for 12 min and 6.0 GB free disk on "
    )


def test_a_slow_api_counts_once_its_p95_stays_over_the_limit(harness: Harness, pressure: MainPressure) -> None:
    clock = FakeClock()
    pressure.times = ApiTimes(clock=clock)
    clock.moment += 600
    for _ in range(30):
        pressure.times.record(1.8)
    limits = Limits(api_p95_ms=1000)
    shortage = pressure.check(limits)
    assert shortage is not None
    assert [cause.text for cause in shortage.causes] == ["API p95 1.8 s over 5 min"]
    assert pressure.check(Limits(api_p95_ms=0)) is None
    pressure.times.record(0.0)
    clock.moment += 600
    assert pressure.check(limits) is None


def test_main_times_its_own_get_requests_to_the_api(harness: Harness) -> None:
    times: ApiTimes = harness.app.state.api_times
    before = len(times.within(timedelta(hours=1)))
    harness.client.get("/api/notifications")
    harness.client.post("/api/notifications/read", json={})
    assert len(times.within(timedelta(hours=1))) == before + 1


def test_a_busy_worker_machine_never_notifies(harness: Harness, pressure: MainPressure) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, "gpu/gpu-01", start, start + timedelta(minutes=20), cpu=100, memory=0.99)
    sync(harness, start + timedelta(minutes=20))
    assert pressure.current is None
    assert of_kind(harness.client, "main_short") == []
    assert not [item for item in inbox(harness.client)["items"] if "gpu-01" in item["text"]]


def test_outcomes_go_only_to_the_person_who_started_the_run(harness: Harness, pressure: MainPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    builder = harness.person(Role.BUILDER, "bea@example.com")
    started = builder.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100})
    assert started.status_code == 201, started.text
    finish(harness, "train")
    sync(harness)
    assert of_kind(builder, "training_finished") == []
    finish(harness, "eval", accuracy=0.9)
    sync(harness)
    [done] = of_kind(builder, "training_finished")
    assert (done["text"], done["action"], done["href"]) == (
        "Support Triage v2: 90.0%, +10.0 vs live",
        "Deploy v2",
        f"/models/{SLUG}/versions/2",
    )
    assert of_kind(harness.client, "training_finished") == []
    [scored] = of_kind(harness.client, "evaluation_done")
    assert scored["text"] == "Support Triage v1 scored 80.0%"
    assert of_kind(builder, "evaluation_done") == []
    sync(harness)
    assert len(rows(harness, "training_finished")) == 1


def test_a_failed_run_tells_its_starter_why(harness: Harness, pressure: MainPressure) -> None:
    create_with_dataset(harness)
    builder = harness.person(Role.BUILDER, "bea@example.com")
    assert builder.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100}).status_code == 201
    claim = harness.claim(["train"])
    assert claim is not None
    assert fail(harness, claim, "CUDA out of memory\nTraceback ...", retryable=False) == 204
    sync(harness)
    [failed] = of_kind(builder, "training_failed")
    assert failed["text"] == "Training Support Triage v1 failed: CUDA out of memory"
    assert (failed["tone"], failed["href"], failed["needs_action"]) == (
        "destructive",
        f"/training/{claim['job_id']}",
        False,
    )
    assert of_kind(harness.client, "training_failed") == []


def test_a_deploy_tells_who_made_it_once_the_version_serves(harness: Harness, pressure: MainPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    sync(harness)
    assert of_kind(harness.client, "deployed") == []
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        base = served_base(model)
        session.add(
            EngineReplica(
                id="engine-1",
                node_id=pressure.node,
                pool=LOCAL_POOL,
                base_model=base,
                engine="fake",
                url="http://127.0.0.1:1",
                state="ready",
            )
        )
        session.commit()
    sync(harness)
    [live] = of_kind(harness.client, "deployed")
    assert (live["text"], live["href"]) == ("Support Triage v1 is live", f"/models/{SLUG}")
    assert of_kind(harness.person(Role.BUILDER, "bea@example.com"), "deployed") == []


def test_an_expiring_key_tells_the_person_who_made_it(harness: Harness, pressure: MainPressure) -> None:
    create_with_dataset(harness)
    made = harness.client.post(
        "/api/keys", json={"name": "billing", "models": [{"kind": "custom", "key": SLUG}], "expires_in_days": 3}
    )
    assert made.status_code == 201, made.text
    sync(harness)
    [expiring] = of_kind(harness.client, "key_expiring")
    assert expiring["text"] == "API key billing expires in 3 days"
    assert of_kind(harness.person(Role.BUILDER, "bea@example.com"), "key_expiring") == []
    assert harness.client.delete(f"/api/keys/{made.json()['id']}").status_code in (200, 204)
    sync(harness)
    assert of_kind(harness.client, "key_expiring") == []


def test_read_state_and_mutes_are_per_person(harness: Harness) -> None:
    builder = harness.person(Role.BUILDER, "bea@example.com")
    notify(harness, model_problem())
    assert (inbox(harness.client)["unread"], inbox(builder)["unread"]) == (1, 1)
    assert harness.client.post("/api/notifications/read", json={}).json() == {"marked": 1}
    assert (inbox(harness.client)["unread"], inbox(builder)["unread"]) == (0, 1)
    [item] = inbox(builder)["items"]
    assert item["read"] is False
    assert builder.post("/api/notifications/read", json={"ids": [item["id"]]}).json() == {"marked": 1}
    assert inbox(builder)["items"][0]["read"] is True
    muted = builder.put("/api/notifications/categories/models", json={"muted": True})
    assert {row["category"]: row["muted"] for row in muted.json()}["models"] is True
    assert inbox(builder)["items"] == []
    assert len(inbox(harness.client)["items"]) == 1
    builder.put("/api/notifications/categories/models", json={"muted": False})
    assert len(inbox(builder)["items"]) == 1


def test_a_viewer_never_sees_platform_health(harness: Harness, pressure: MainPressure) -> None:
    viewer = harness.person(Role.VIEWER, "vic@example.com")
    builder = harness.person(Role.BUILDER, "bea@example.com")
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    notify(harness, model_problem())
    assert [item["kind"] for item in inbox(harness.client)["items"]] == ["model_down", "main_short"]
    assert [item["kind"] for item in inbox(viewer)["items"]] == ["model_down"]
    assert [item["kind"] for item in inbox(builder)["items"]] == ["model_down"]
    assert inbox(viewer, "action")["needs_action"] == 1
    categories = [row["category"] for row in viewer.get("/api/notifications/categories").json()]
    assert categories == ["models"]
    assert viewer.put("/api/notifications/categories/health", json={"muted": True}).status_code == 403
    assert "health" in [row["category"] for row in harness.client.get("/api/notifications/categories").json()]


def test_a_repeat_updates_the_open_notification(harness: Harness, pressure: MainPressure) -> None:
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    harness.client.post("/api/notifications/read", json={})
    pressure.free_disk = lambda: 1 * GIB
    sync(harness)
    [alert] = of_kind(harness.client, "main_short")
    assert "1.0 GB free disk" in alert["text"]
    assert alert["read"] is True
    pressure.free_disk = lambda: QUIET_DISK
    sync(harness)
    assert of_kind(harness.client, "main_short") == []
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    [again] = of_kind(harness.client, "main_short")
    assert (again["id"], again["read"]) == (alert["id"], False)
    [row] = rows(harness, "main_short")
    assert row.repeats == 1


def test_notifications_are_kept_30_days(harness: Harness) -> None:
    moment = now()
    old, recent = moment - timedelta(days=31), moment - timedelta(days=29)
    news = Raise(
        key="job:1",
        kind="training_finished",
        category="training",
        tone="success",
        text="Support Triage v2: 90.0%",
        href="/models/support-triage/versions/2",
        action="Open v2",
        needs_action=False,
        role=Role.BUILDER,
    )
    notify(harness, news, old)
    notify(harness, Raise(**{**news.__dict__, "key": "job:2"}), recent)
    gone = notify(harness, model_problem("problem:old"), old)
    kept = notify(harness, model_problem("problem:still-open"), old)
    with harness.sessions() as session:
        resolved = session.get(Notification, gone)
        assert resolved is not None
        resolved.resolved_at = old
        assert prune(session, moment) == 2
        session.commit()
        left = set(session.scalars(select(Notification.key)))
        assert left == {"job:2", "problem:still-open"}
        assert session.get(Notification, kept) is not None
        assert session.scalar(select(func.count()).select_from(Notification)) == 2
