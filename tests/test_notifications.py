from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import false, func, select

from minibrain.api.problems import Kind, Problem, Scope
from minibrain.auth.roles import Role
from minibrain.models.deployments import served_base
from minibrain.models.hardware import GIB, LOCAL_POOL
from minibrain.models.machine_metrics import MachineSample
from minibrain.notifications import needs, store
from minibrain.notifications import notifier as notifier_module
from minibrain.notifications.needs import problem_raises
from minibrain.notifications.outcomes import MINUS
from minibrain.notifications.pressure import ApiTimes, CoordinatorPressure, Limits
from minibrain.notifications.store import Raise, prune, raise_one
from minibrain.registry.models import (
    BaseModel,
    EngineReplica,
    Job,
    JobKind,
    JobStatus,
    Model,
    Notification,
    NotificationRead,
    User,
    now,
)
from tests.conftest import ADMIN_EMAIL, QUIET_DISK, Harness
from tests.test_flow import SLUG, add_version, create_with_dataset, deploy, finish
from tests.test_jobs import fail
from tests.test_teardown import writable

SPACING = timedelta(seconds=15)


class FakeClock:
    def __init__(self) -> None:
        self.moment = 1000.0

    def __call__(self) -> float:
        return self.moment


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


def test_coordinator_must_stay_busy_before_admins_hear_and_the_alert_clears_itself(
    harness: Harness, pressure: CoordinatorPressure
) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, pressure.node, start, start + timedelta(minutes=4), cpu=98)
    sync(harness, start + timedelta(minutes=4))
    assert of_kind(harness.client, "coordinator_short") == []
    load(harness, pressure.node, start + timedelta(minutes=4, seconds=15), start + timedelta(minutes=7), cpu=98)
    sync(harness, start + timedelta(minutes=7))
    [alert] = of_kind(harness.client, "coordinator_short")
    assert alert["text"] == (
        f"minibrain is short of resources: CPU 98% for 7 min on {pressure.host}. The UI and API may be slow."
    )
    assert (alert["needs_action"], alert["tone"], alert["category"]) == (True, "warning", "health")
    problems = harness.client.get("/api/problems").json()
    assert [item["text"] for item in problems if item["kind"] == "coordinator_short"] == [
        f"{pressure.host} is short of resources: CPU 98% for 7 min; the UI and API may be slow"
    ]
    load(harness, pressure.node, start + timedelta(minutes=7, seconds=15), start + timedelta(minutes=8), cpu=20)
    sync(harness, start + timedelta(minutes=8))
    assert of_kind(harness.client, "coordinator_short") == []
    assert [row.resolved_at is not None for row in rows(harness, "coordinator_short")] == [True]
    assert not [item for item in harness.client.get("/api/problems").json() if item["kind"] == "coordinator_short"]


def test_the_alert_names_every_cause_and_what_runs_on_coordinator(
    harness: Harness, pressure: CoordinatorPressure
) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, pressure.node, start, start + timedelta(minutes=12), cpu=95, memory=0.93)
    pressure.free_disk = lambda: 6 * GIB
    sync(harness, start + timedelta(minutes=12))
    [alert] = of_kind(harness.client, "coordinator_short")
    assert alert["text"].startswith(
        "minibrain is short of resources: CPU 95% for 12 min, memory 93% for 12 min and 6.0 GB free disk on "
    )


def test_a_slow_api_counts_once_its_p95_stays_over_the_limit(harness: Harness, pressure: CoordinatorPressure) -> None:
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


def test_coordinator_times_its_own_get_requests_to_the_api(harness: Harness) -> None:
    times: ApiTimes = harness.app.state.api_times
    before = len(times.within(timedelta(hours=1)))
    harness.client.get("/api/notifications")
    harness.client.post("/api/notifications/read", json={})
    assert len(times.within(timedelta(hours=1))) == before + 1


def test_a_busy_worker_machine_never_notifies(harness: Harness, pressure: CoordinatorPressure) -> None:
    start = now() - timedelta(minutes=30)
    load(harness, "gpu/gpu-01", start, start + timedelta(minutes=20), cpu=100, memory=0.99)
    sync(harness, start + timedelta(minutes=20))
    assert pressure.current is None
    assert of_kind(harness.client, "coordinator_short") == []
    assert not [item for item in inbox(harness.client)["items"] if "gpu-01" in item["text"]]


def test_outcomes_go_only_to_the_person_who_started_the_run(harness: Harness, pressure: CoordinatorPressure) -> None:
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


def test_a_finished_run_says_whether_it_meets_the_target(harness: Harness, pressure: CoordinatorPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    assert harness.client.put(f"/api/models/{SLUG}/target", json={"target": 0.85}).status_code == 200
    builder = harness.person(Role.BUILDER, "bea@example.com")
    for accuracy in (0.9, 0.8):
        started = builder.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100})
        assert started.status_code == 201, started.text
        finish(harness, "train")
        finish(harness, "eval", accuracy=accuracy)
    sync(harness)
    found = sorted((item["text"], item["action"]) for item in of_kind(builder, "training_finished"))
    assert found == [
        ("Support Triage v2: 90.0%, target 85% met, +10.0 vs live", "Deploy v2"),
        ("Support Triage v3: 80.0%, target 85% not met, \u00b10 vs live", "Open v3"),
    ]


def test_a_failed_run_tells_its_starter_why(harness: Harness, pressure: CoordinatorPressure) -> None:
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


def test_a_deploy_tells_who_made_it_once_the_version_serves(harness: Harness, pressure: CoordinatorPressure) -> None:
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


def test_an_expiring_key_tells_the_person_who_made_it(harness: Harness, pressure: CoordinatorPressure) -> None:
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


def test_a_viewer_never_sees_platform_health(harness: Harness, pressure: CoordinatorPressure) -> None:
    viewer = harness.person(Role.VIEWER, "vic@example.com")
    builder = harness.person(Role.BUILDER, "bea@example.com")
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    notify(harness, model_problem())
    assert [item["kind"] for item in inbox(harness.client)["items"]] == ["model_down", "coordinator_short"]
    assert [item["kind"] for item in inbox(viewer)["items"]] == ["model_down"]
    assert [item["kind"] for item in inbox(builder)["items"]] == ["model_down"]
    assert inbox(viewer, "action")["needs_action"] == 1
    categories = [row["category"] for row in viewer.get("/api/notifications/categories").json()]
    assert categories == ["models"]
    assert viewer.put("/api/notifications/categories/health", json={"muted": True}).status_code == 403
    assert "health" in [row["category"] for row in harness.client.get("/api/notifications/categories").json()]


def test_a_repeat_updates_the_open_notification(harness: Harness, pressure: CoordinatorPressure) -> None:
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    harness.client.post("/api/notifications/read", json={})
    pressure.free_disk = lambda: 1 * GIB
    sync(harness)
    [alert] = of_kind(harness.client, "coordinator_short")
    assert "1.0 GB free disk" in alert["text"]
    assert alert["read"] is True
    pressure.free_disk = lambda: QUIET_DISK
    sync(harness)
    assert of_kind(harness.client, "coordinator_short") == []
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    [again] = of_kind(harness.client, "coordinator_short")
    assert (again["id"], again["read"]) == (alert["id"], False)
    [row] = rows(harness, "coordinator_short")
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
    fresh = notify(harness, Raise(**{**news.__dict__, "key": "job:2"}), recent)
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
    assert {item["id"] for item in inbox(harness.client)["items"]} == {fresh, kept}


def problem(kind: Kind, scope: Scope, text: str, machine: str | None = None) -> Problem:
    return Problem(
        id=f"{kind}:{machine or 'support-triage'}",
        kind=kind,
        severity="critical",
        scope=scope,
        subject=machine or SLUG,
        text=text,
        href="/infrastructure",
        since=None,
        machine=machine,
    )


def test_health_problems_reach_admins_and_model_problems_reach_everyone(
    harness: Harness, pressure: CoordinatorPressure
) -> None:
    found = [
        problem("disk_low", "storage", "gpu-01's disk (/data) has only 6.2 GB free", "rack/gpu-01"),
        problem("machine_offline", "machine", "gpu-01 is offline", "rack/gpu-01"),
        problem("audit_chain_broken", "system", "Audit log integrity broken at #12"),
        problem("engine_failed", "engine", "The engine for Support Triage failed to start"),
        problem("model_down", "model", "Support Triage v1 is live, but no engine is running it"),
    ]
    for item in problem_raises(found, None):
        notify(harness, item)
    actions = {item["kind"]: item["action"] for item in inbox(harness.client)["items"]}
    assert actions == {
        "disk_low": "Free up space",
        "machine_offline": "Open machine",
        "audit_chain_broken": "Open audit log",
        "engine_failed": "Open model",
        "model_down": "Open model",
    }
    assert all(item["needs_action"] for item in inbox(harness.client)["items"])
    viewer = harness.person(Role.VIEWER, "vic@example.com")
    builder = harness.person(Role.BUILDER, "bea@example.com")
    assert {item["kind"] for item in inbox(viewer)["items"]} == {"engine_failed", "model_down"}
    assert {item["kind"] for item in inbox(builder)["items"]} == {"engine_failed", "model_down"}


def test_coordinators_own_low_disk_shows_once_as_the_resource_alert(
    harness: Harness, pressure: CoordinatorPressure
) -> None:
    pressure.free_disk = lambda: 2 * GIB
    sync(harness)
    shortage = pressure.current
    assert shortage is not None
    own = problem("disk_low", "storage", "the coordinator has only 2.0 GB free", shortage.node)
    other = problem("disk_low", "storage", "gpu-01's disk (/data) has only 6.2 GB free", "rack/gpu-01")
    assert [item.text for item in problem_raises([own, other], shortage)] == [other.text]


def test_a_better_version_its_deploy_rule_blocks_asks_builders(
    harness: Harness, pressure: CoordinatorPressure, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    refusal = SimpleNamespace(passed=False, reason=lambda: "p95 latency 900 ms is over 500 ms")
    monkeypatch.setattr(needs, "passing_candidate", lambda model: None)
    monkeypatch.setattr(needs, "decision", lambda model, version: refusal)
    sync(harness)
    [blocked] = of_kind(harness.client, "deploy_blocked")
    assert blocked["text"] == (
        "Support Triage v2 beats live, but its deploy rule blocks it: p95 latency 900 ms is over 500 ms"
    )
    assert (blocked["href"], blocked["action"], blocked["needs_action"]) == (
        f"/models/{SLUG}/evaluation",
        "Open evaluation",
        True,
    )
    assert of_kind(harness.person(Role.BUILDER, "bea@example.com"), "deploy_blocked") != []
    assert of_kind(harness.person(Role.VIEWER, "vic@example.com"), "deploy_blocked") == []
    monkeypatch.setattr(needs, "decision", lambda model, version: SimpleNamespace(passed=True))
    sync(harness)
    assert of_kind(harness.client, "deploy_blocked") == []


def test_answers_waiting_for_review_ask_builders_until_reviewed(
    harness: Harness, pressure: CoordinatorPressure
) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    played = harness.client.post(
        f"/api/models/{SLUG}/feedback",
        json={"rating": "down", "input": "where is my refund", "output": "billing", "version": 1},
    )
    assert played.status_code == 201, played.text
    sync(harness)
    [waiting] = of_kind(harness.client, "review_waiting")
    assert (waiting["text"], waiting["action"]) == ("1 answer waits for review for Support Triage", "Review")
    assert of_kind(harness.person(Role.VIEWER, "vic@example.com"), "review_waiting") == []
    reviewed = harness.client.post(
        f"/api/feedback/{played.json()['id']}/review", json={"decision": "accept", "label": "billing"}
    )
    assert reviewed.status_code == 200, reviewed.text
    sync(harness)
    assert of_kind(harness.client, "review_waiting") == []


def test_a_failed_scoring_tells_its_starter_why(harness: Harness, pressure: CoordinatorPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    claim = harness.claim(["eval"])
    assert claim is not None
    assert fail(harness, claim, "judge model is not downloaded", retryable=False) == 204
    sync(harness)
    [failed] = of_kind(harness.client, "evaluation_failed")
    assert failed["text"] == "Scoring Support Triage v1 failed: judge model is not downloaded"
    assert (failed["tone"], failed["action"]) == ("destructive", "Open scores")
    assert of_kind(harness.person(Role.BUILDER, "bea@example.com"), "evaluation_failed") == []


def test_a_worse_version_finishes_without_a_deploy_button(harness: Harness, pressure: CoordinatorPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.4)
    sync(harness)
    [done] = of_kind(harness.client, "training_finished")
    assert (done["text"], done["action"]) == (f"Support Triage v2: 40.0%, {MINUS}40.0 vs live", "Open v2")


def serve_current(harness: Harness, node: str) -> None:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        base = served_base(model)
        if session.get(EngineReplica, f"engine-{base}") is not None:
            return
        session.add(
            EngineReplica(
                id=f"engine-{base}",
                node_id=node,
                pool=LOCAL_POOL,
                base_model=base,
                engine="fake",
                url="http://127.0.0.1:1",
                state="ready",
            )
        )
        session.commit()


def test_a_rollback_tells_who_made_it(harness: Harness, pressure: CoordinatorPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    deploy(harness, 1)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    deploy(harness, 2)
    serve_current(harness, pressure.node)
    sync(harness)
    deploy(harness, 1)
    serve_current(harness, pressure.node)
    sync(harness)
    [back] = of_kind(harness.client, "rolled_back")
    assert (back["text"], back["action"]) == ("Support Triage is rolled back to v1", "Open model")
    assert of_kind(harness.person(Role.BUILDER, "bea@example.com"), "rolled_back") == []


def finished_job(harness: Harness, kind: str, failed: bool, **fields: Any) -> int:
    with harness.sessions() as session:
        admin = session.scalar(select(User).where(User.email == ADMIN_EMAIL))
        assert admin is not None
        job = Job(
            kind=kind,
            params={},
            status=JobStatus.FAILED if failed else JobStatus.SUCCEEDED,
            error="disk full\nTraceback ..." if failed else None,
            finished_at=now(),
            started_by_id=admin.id,
            **fields,
        )
        session.add(job)
        session.commit()
        return job.id


def test_exports_and_downloads_tell_who_started_them(harness: Harness, pressure: CoordinatorPressure) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    base_id, base_name = "qwen3-4b", "Qwen3 4B"
    with harness.sessions() as session:
        session.add(BaseModel(id=base_id, source="huggingface", name=base_name, status="ready"))
        session.commit()
    exported = {"model_slug": SLUG, "model_name": "Support Triage", "version_number": 1}
    finished_job(harness, JobKind.EXPORT, False, **exported)
    failed_export = finished_job(harness, JobKind.EXPORT, True, **exported)
    finished_job(harness, JobKind.DOWNLOAD, False, base_model_id=base_id)
    failed_download = finished_job(harness, JobKind.DOWNLOAD, True, base_model_id=base_id)
    sync(harness)
    texts = {item["kind"]: (item["text"], item["href"]) for item in inbox(harness.client)["items"]}
    assert texts["export_ready"] == (
        "Support Triage v1 is exported and ready to download",
        f"/models/{SLUG}/versions/1",
    )
    assert texts["export_failed"] == ("Exporting Support Triage v1 failed: disk full", f"/jobs/{failed_export}")
    assert texts["download_ready"][0] == f"{base_name} is downloaded and ready to use"
    assert texts["download_failed"] == (f"Downloading {base_name} failed: disk full", f"/jobs/{failed_download}")
    assert inbox(harness.person(Role.BUILDER, "bea@example.com"))["items"] == []


def test_finished_ones_clear_for_you_and_what_needs_action_stays_until_fixed(harness: Harness) -> None:
    builder = harness.person(Role.BUILDER, "bea@example.com")
    news = Raise(
        key="job:7",
        kind="training_finished",
        category="training",
        tone="success",
        text="Support Triage v2: 90.0%",
        href=f"/models/{SLUG}/versions/2",
        action="Open v2",
        needs_action=False,
        role=Role.BUILDER,
    )
    finished = notify(harness, news)
    open_problem = notify(harness, model_problem())
    refused = harness.client.post("/api/notifications/clear", json={"ids": [open_problem]})
    assert refused.json() == {"cleared": 0}
    assert harness.client.post("/api/notifications/clear", json={"ids": [finished]}).json() == {"cleared": 1}
    assert [item["kind"] for item in inbox(harness.client)["items"]] == ["model_down"]
    assert {item["kind"] for item in inbox(builder)["items"]} == {"model_down", "training_finished"}
    assert builder.post("/api/notifications/read", json={}).json() == {"marked": 2}
    assert builder.post("/api/notifications/clear", json={}).json() == {"cleared": 1}
    assert [item["kind"] for item in inbox(builder)["items"]] == ["model_down"]
    assert inbox(builder)["unread"] == 0


def test_marking_read_twice_at_once_keeps_one_row(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    notify(harness, model_problem())
    assert harness.client.post("/api/notifications/read", json={}).json() == {"marked": 1}
    monkeypatch.setattr(store, "read_by", lambda _person: false())
    assert harness.client.post("/api/notifications/read", json={}).status_code == 200
    with harness.sessions() as session:
        assert session.scalar(select(func.count()).select_from(NotificationRead)) == 1


def test_the_platform_checks_run_before_the_notifier_writes(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    real = notifier_module.collect

    def spied(*args: Any, **kwargs: Any) -> Any:
        seen.append(writable(harness))
        return real(*args, **kwargs)

    monkeypatch.setattr(notifier_module, "collect", spied)
    monkeypatch.setattr(notifier_module, "release_raise", lambda *_args: model_problem("release:new"))
    sync(harness)
    assert seen == [True]
