from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select

from minibrain.auth.roles import Role
from minibrain.registry.models import (
    AuditEvent,
    FailureMode,
    Feedback,
    Job,
    JobKind,
    JobStatus,
    LiveScore,
    Model,
    RequestLog,
    now,
)
from minibrain.tasks.failure_modes import Low, cluster, common_words, words_name
from minibrain.tasks.live_scoring import (
    HOURLY,
    JUDGING,
    SCORED,
    forget_empty_modes,
    regroup,
    sampled,
    tick,
)
from tests.conftest import Harness
from tests.test_feedback import chat
from tests.test_flow import SLUG
from tests.test_gateway import servable
from tests.test_general import JUDGE, create_assistant

SCORING = f"/api/models/{SLUG}/live-scoring"
ASSISTANT = "assistant-1"
REFUNDS = [
    ("Where is my refund for order 1", "the answer left out the refund amount"),
    ("Refund for my order has not arrived", "it left out the refund amount and date"),
    ("I want my refund money back", "no refund amount given"),
]
PASSWORDS = [
    ("How do I reset my password", "wrong password reset steps"),
    ("Password reset link is broken", "gave the wrong password reset steps"),
]
STRAY = [("What colour is the sky", "rude tone")]


def keep(harness: Harness, slug: str = SLUG, kept: bool = True) -> None:
    response = harness.client.put(f"/api/models/{slug}/request-bodies", json={"kept": kept})
    assert response.status_code == 200, response.text


def turn_on(harness: Harness, slug: str = SLUG, share: float = 1.0) -> dict[str, Any]:
    response = harness.client.put(f"/api/models/{slug}/live-scoring", json={"enabled": True, "share": share})
    assert response.status_code == 200, response.text
    return response.json()


def add_logs(harness: Harness, slug: str, outputs: list[tuple[str, str]], at: datetime | None = None) -> list[int]:
    moment = at or now()
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == slug))
        assert model is not None
        rows = [
            RequestLog(
                at=moment,
                model_id=model.id,
                model=slug,
                version=model.current_version,
                status=200,
                latency_ms=10.0,
                response_id=f"chatcmpl-{slug}-{index}-{moment.timestamp()}",
                input=text,
                output=answer,
                model_slug=slug,
                model_name=model.name,
            )
            for index, (text, answer) in enumerate(outputs)
        ]
        session.add_all(rows)
        session.commit()
        return [row.id for row in rows]


def ticked(harness: Harness, slug: str = SLUG, moment: datetime | None = None) -> Any:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == slug))
        assert model is not None
        result = tick(session, harness.settings, model, moment)
        session.commit()
        return result


def live_rows(harness: Harness) -> list[LiveScore]:
    with harness.sessions() as session:
        return list(session.scalars(select(LiveScore).order_by(LiveScore.request_log_id)))


def test_sampling_takes_a_stable_share_of_answers() -> None:
    picked = [sampled(f"chatcmpl-{index}", index, 0.05) for index in range(20000)]
    assert 0.04 < sum(picked) / len(picked) < 0.06
    assert picked == [sampled(f"chatcmpl-{index}", index, 0.05) for index in range(20000)]
    assert sampled(None, 7, 1.0) and not sampled(None, 7, 0.0)


def test_live_scoring_needs_kept_inputs_and_answers(harness: Harness) -> None:
    servable(harness)
    refused = harness.client.put(SCORING, json={"enabled": True})
    assert refused.status_code == 409
    assert "Keep request inputs and answers" in refused.json()["detail"]
    keep(harness)
    info = turn_on(harness, share=0.1)
    assert (info["enabled"], info["share"], info["active"], info["blocked"]) == (True, 0.1, True, "none")
    assert (info["graders"], info["metric"], info["hourly"]) == (["in_label_set"], "in_label_set", HOURLY)
    with harness.sessions() as session:
        event = session.scalars(select(AuditEvent).where(AuditEvent.action == "model.live_scoring")).one()
        assert (event.detail["from"]["enabled"], event.detail["to"]) == (False, {"enabled": True, "share": 0.1})
    viewer = harness.person(Role.VIEWER)
    assert viewer.get(SCORING).status_code == 200
    assert viewer.put(SCORING, json={"enabled": False}).status_code == 403
    keep(harness, kept=False)
    assert harness.client.get(SCORING).json()["blocked"] == "content"
    add_logs(harness, SLUG, [("I was charged twice", "billing")])
    assert ticked(harness).sampled == 0
    assert live_rows(harness) == []


def test_only_answers_after_it_is_turned_on_are_sampled(harness: Harness) -> None:
    headers = servable(harness)
    keep(harness)
    chat(harness, headers)
    harness.flush_logs()
    turn_on(harness)
    chat(harness, headers)
    harness.flush_logs()
    result = ticked(harness)
    assert (result.sampled, result.scored) == (1, 1)
    [live] = live_rows(harness)
    assert (live.state, live.metric, live.score, live.scores) == (SCORED, "in_label_set", 1.0, {"in_label_set": 1.0})
    assert ticked(harness).sampled == 0


def test_contract_checks_score_without_an_expected_answer(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    turn_on(harness)
    add_logs(harness, SLUG, [("charged twice", "billing"), ("app crashes", "I think it is a bug in the app")])
    ticked(harness)
    found = [(live.score, live.reason) for live in live_rows(harness)]
    assert found == [(1.0, None), (0.0, "not one of the labels")]
    report = harness.client.get(f"/api/models/{SLUG}/live-scores?days=7").json()
    assert report["metric"] == "in_label_set"
    assert (report["recent"], report["recent_scored"], report["waiting"]) == (0.5, 2, 0)
    assert [day["scored"] for day in report["days"]][-1] == 2 and report["days"][-1]["low"] == 1
    assert report["held_out"]["version"] == 0 and report["held_out"]["metric"] == "in_label_set"
    assert report["gap"] == pytest.approx(report["held_out"]["score"] - 0.5)


def test_sampling_is_capped_per_hour_and_never_backlogged(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    turn_on(harness)
    ids = add_logs(harness, SLUG, [(f"question {index}", "billing") for index in range(HOURLY + 50)])
    assert ticked(harness).sampled == HOURLY
    ids += add_logs(harness, SLUG, [("one more", "billing")])
    assert ticked(harness).sampled == 0
    later = now() + timedelta(hours=2)
    add_logs(harness, SLUG, [("next hour", "billing")])
    assert ticked(harness, moment=later).sampled == 1
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None and model.live_cursor == max(ids) + 1


def judged_assistant(harness: Harness) -> dict[str, str]:
    create_assistant(harness)
    harness.client.put(f"/api/models/{ASSISTANT}/judge", json={"model": JUDGE})
    harness.client.put(f"/api/models/{ASSISTANT}/graders", json={"graders": [{"name": "judge", "rubric": "Helpful?"}]})
    response = harness.client.post(f"/api/models/{ASSISTANT}/versions", json={"kind": "prompt"})
    assert response.status_code == 201, response.text
    promoted = harness.client.post(f"/api/models/{ASSISTANT}/versions/1/promote")
    assert promoted.status_code == 200, promoted.text
    keep(harness, ASSISTANT)
    turn_on(harness, ASSISTANT)
    return {"slug": ASSISTANT}


def complete_judge(harness: Harness, score: float, reason: str) -> dict[str, Any]:
    claim = harness.claim([JobKind.JUDGE])
    assert claim is not None, "no judge job queued"
    keys = [item["key"] for item in claim["params"]["items"]]
    result = {"scores": dict.fromkeys(keys, score), "reasons": dict.fromkeys(keys, reason)}
    body = {"token": claim["token"], "result": result}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return claim


def test_the_judge_scores_live_answers_as_its_own_job_without_a_reference(harness: Harness) -> None:
    judged_assistant(harness)
    add_logs(harness, ASSISTANT, [("Where is my refund", "Soon."), ("Reset my password", "No.")])
    result = ticked(harness, ASSISTANT)
    assert result.job is not None and result.scored == 0
    assert {live.state for live in live_rows(harness)} == {JUDGING}
    assert ticked(harness, ASSISTANT).job is None
    claim = complete_judge(harness, 0.25, "Too short to help.")
    params = claim["params"]
    assert (params["live"], params["judge"], params["rubric"]) == (True, JUDGE, "Helpful?")
    assert [item["expected"] for item in params["items"]] == ["", ""]
    rows = live_rows(harness)
    assert [(live.state, live.metric, live.score, live.reason) for live in rows] == [
        (SCORED, "judge", 0.25, "Too short to help."),
        (SCORED, "judge", 0.25, "Too short to help."),
    ]
    with harness.sessions() as session:
        job = session.get(Job, claim["job_id"])
        assert job is not None and job.version_id is None
        assert (job.params["items"], job.params["items_count"]) == ([], 2)
    assert harness.client.get(f"/api/models/{ASSISTANT}/live-scoring").json()["graders"] == ["judge"]


def test_a_failed_judge_job_leaves_no_score_and_no_kept_content(harness: Harness) -> None:
    judged_assistant(harness)
    add_logs(harness, ASSISTANT, [("Where is my refund", "Soon.")])
    job = ticked(harness, ASSISTANT).job
    assert job is not None
    with harness.sessions() as session:
        found = session.get(Job, job.id)
        assert found is not None
        harness.queue.finish(session, found, JobStatus.FAILED, "the judge ran out of memory")
        session.commit()
    [live] = live_rows(harness)
    assert (live.state, live.score) == ("skipped", None)
    with harness.sessions() as session:
        found = session.get(Job, job.id)
        assert found is not None and found.params["items"] == []


def test_failure_modes_group_by_input_and_reason() -> None:
    lows = [Low(index, text, reason) for index, (text, reason) in enumerate(REFUNDS + PASSWORDS + STRAY)]
    groups = cluster(lows)
    assert groups == [[0, 1, 2], [3, 4]]
    assert common_words([lows[index] for index in groups[0]]) == ["refund", "amount", "left"]
    assert words_name(common_words([lows[index] for index in groups[1]])) == "password · reset · steps"
    assert words_name([]) == "Low scores"
    assert cluster(list(reversed(lows))) == groups


def add_lows(harness: Harness, slug: str, rows: list[tuple[str, str]], at: datetime | None = None) -> list[int]:
    ids = add_logs(harness, slug, [(text, "Sorry.") for text, _ in rows], at)
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == slug))
        assert model is not None
        for log_id, (_, reason) in zip(ids, rows, strict=True):
            log = session.get(RequestLog, log_id)
            assert log is not None
            session.add(
                LiveScore(
                    request_log_id=log_id,
                    model_id=model.id,
                    version=log.version,
                    at=log.at,
                    state=SCORED,
                    metric="judge",
                    score=0.0,
                    scores={"judge": 0.0},
                    reason=reason,
                    scored_at=log.at,
                )
            )
        session.commit()
    return ids


def grouped(harness: Harness, slug: str) -> list[FailureMode]:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == slug))
        assert model is not None
        modes = regroup(session, model, now())
        session.commit()
        return modes


def test_failure_modes_are_named_by_words_without_a_judge_and_kept_stable(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    add_lows(harness, SLUG, REFUNDS + PASSWORDS + STRAY)
    first = grouped(harness, SLUG)
    assert [(mode.name, mode.named_by, mode.size) for mode in first] == [
        ("refund · amount · left", "words", 3),
        ("password · reset · steps", "words", 2),
    ]
    add_lows(harness, SLUG, [("Still no refund for my order", "refund amount missing again")])
    again = grouped(harness, SLUG)
    assert [(mode.id, mode.size) for mode in again] == [(first[0].id, 4), (first[1].id, 2)]
    report = harness.client.get(f"/api/models/{SLUG}/failure-modes").json()
    assert (report["low"], report["ungrouped"], report["content"]) == (7, 1, True)
    top = report["modes"][0]
    assert (top["name"], top["count"], len(top["trend"]), top["trend"][-1]) == ("refund · amount · order", 4, 14, 4)
    assert top["examples"][0]["input"] == "Still no refund for my order"
    assert top["examples"][0]["reason"] == "refund amount missing again"
    viewer = harness.person(Role.VIEWER).get(f"/api/models/{SLUG}/failure-modes").json()
    assert viewer["content"] is False
    assert [(mode["name"], mode["examples"], mode["count"]) for mode in viewer["modes"]] == [
        (None, [], 4),
        (None, [], 2),
    ]


def test_failure_modes_are_named_by_the_judge_where_one_is_set(harness: Harness) -> None:
    judged_assistant(harness)
    add_lows(harness, ASSISTANT, REFUNDS)
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == ASSISTANT))
        assert model is not None
        tick(session, harness.settings, model)
        session.commit()
    grouped(harness, ASSISTANT)
    ticked(harness, ASSISTANT)
    claim = harness.claim([JobKind.JUDGE])
    assert claim is not None
    [group] = claim["params"]["naming"]
    assert len(group["examples"]) == 3 and group["examples"][0]["reason"]
    result = {"names": {str(group["mode"]): "Refund amounts left out"}}
    body = {"token": claim["token"], "result": result}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    with harness.sessions() as session:
        mode = session.get(FailureMode, group["mode"])
        assert mode is not None and (mode.name, mode.named_by) == ("Refund amounts left out", "judge")
        job = session.get(Job, claim["job_id"])
        assert job is not None and "naming" not in job.params
    assert grouped(harness, ASSISTANT)[0].name == "Refund amounts left out"


def test_a_failure_mode_goes_to_the_review_queue_once(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    add_lows(harness, SLUG, REFUNDS)
    [mode] = grouped(harness, SLUG)
    path = f"/api/models/{SLUG}/failure-modes/{mode.id}/review"
    assert harness.person(Role.VIEWER).post(path).status_code == 403
    sent = harness.client.post(path)
    assert sent.status_code == 200, sent.text
    assert sent.json() == {"sent": 3, "skipped": 0}
    assert harness.client.post(path).json() == {"sent": 0, "skipped": 3}
    with harness.sessions() as session:
        items = list(session.scalars(select(Feedback).order_by(Feedback.id)))
        assert [(item.origin, item.rating, item.status) for item in items] == [("live", "down", "pending")] * 3
        assert items[0].comment is not None and items[0].comment.startswith("Failure mode: refund · amount · left.")
        assert {item.input for item in items} == {text for text, _ in REFUNDS}
        events = session.scalars(select(AuditEvent).where(AuditEvent.action == "feedback.failure_mode")).all()
        assert [event.detail["sent"] for event in events] == [3, 0]
    example = harness.client.get(f"/api/models/{SLUG}/failure-modes").json()["modes"][0]["examples"][0]
    assert example["in_review"] is True
    assert harness.client.post(f"/api/models/{SLUG}/failure-modes/999/review").status_code == 404


def test_purged_request_logs_take_their_scores_and_empty_modes_with_them(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    add_lows(harness, SLUG, REFUNDS)
    grouped(harness, SLUG)
    with harness.sessions() as session:
        session.execute(delete(RequestLog))
        session.commit()
        assert session.scalars(select(LiveScore)).all() == []
        assert forget_empty_modes(session) == 1
        session.commit()
        assert session.scalars(select(FailureMode)).all() == []


def test_a_live_score_far_below_held_out_is_a_problem(harness: Harness) -> None:
    servable(harness)
    keep(harness)
    turn_on(harness)
    add_logs(harness, SLUG, [(f"question {index}", "not a label at all") for index in range(25)])
    ticked(harness)
    problems = harness.client.get(f"/api/problems?model={SLUG}").json()
    [gap] = [problem for problem in problems if problem["kind"] == "live_score_gap"]
    assert gap["href"] == f"/models/{SLUG}/monitoring"
    assert "points lower live than v0 held out" in gap["text"]
    keep(harness, kept=False)
    assert not [
        problem for problem in harness.client.get("/api/problems").json() if problem["kind"] == "live_score_gap"
    ]


def test_a_mode_the_judge_could_not_name_keeps_its_words_and_is_not_asked_again(harness: Harness) -> None:
    judged_assistant(harness)
    add_lows(harness, ASSISTANT, REFUNDS)
    grouped(harness, ASSISTANT)
    ticked(harness, ASSISTANT)
    claim = harness.claim([JobKind.JUDGE])
    assert claim is not None and claim["params"]["naming"]
    body = {"token": claim["token"], "result": {"names": {}}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    [mode] = grouped(harness, ASSISTANT)
    assert (mode.name, mode.named_by) == ("refund · amount · left", "unnamed")
    ticked(harness, ASSISTANT)
    assert harness.claim([JobKind.JUDGE]) is None
    report = harness.client.get(f"/api/models/{ASSISTANT}/failure-modes").json()
    assert report["modes"][0]["named_by"] == "words"


def test_answers_waiting_on_a_judge_the_version_no_longer_has_are_skipped(harness: Harness) -> None:
    judged_assistant(harness)
    add_logs(harness, ASSISTANT, [("Where is my refund", "Soon.")])
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == ASSISTANT))
        assert model is not None
        version = next(item for item in model.versions if item.number == 1)
        version.graders = [{"name": "text_similarity"}]
        log = session.scalars(select(RequestLog).where(RequestLog.model_id == model.id)).one()
        session.add(LiveScore(request_log_id=log.id, model_id=model.id, version=1, at=log.at, state=JUDGING))
        model.live_cursor = log.id
        session.commit()
    assert ticked(harness, ASSISTANT).job is None
    [live] = live_rows(harness)
    assert (live.state, live.score) == ("skipped", None)
