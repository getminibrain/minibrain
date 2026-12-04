from typing import Any

Json = dict[str, Any]

SHOWN_MISTAKES = 5
SHOWN_TEXT = 400
BASE_FIELDS = ("key", "name", "kind", "publisher", "status", "deployed", "size_bytes", "revision", "description")


def short(text: Any, limit: int = SHOWN_TEXT) -> Any:
    if not isinstance(text, str) or len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def present(found: Json) -> Json:
    return {key: value for key, value in found.items() if value is not None and value != [] and value != {}}


def scores_of(split: Json | None) -> dict[str, float] | None:
    if not split:
        return None
    return {item["metric"]: item["value"] for item in split.get("scores", [])}


def split_view(split: Json | None) -> Json | None:
    if not split:
        return None
    return present(
        {
            "examples": split.get("examples"),
            "invalid_rate": split.get("invalid_rate"),
            "scores": scores_of(split),
            "judge_pending": split.get("judge_pending") or None,
        }
    )


def rule_view(promotion: Json | None) -> Json | None:
    if promotion is None:
        return None
    checks = [
        {"check": item["name"], "passed": item["passed"], "detail": item["detail"]} for item in promotion["checks"]
    ]
    return {"passes": promotion["passed"], "scored": promotion["scored"], "checks": checks}


def job_brief(job: Json | None) -> Json | None:
    if job is None:
        return None
    return present(
        {
            "job": job["id"],
            "kind": job["kind"],
            "status": job["status"],
            "model": job.get("model"),
            "version": job.get("version"),
            "progress": job.get("progress"),
            "score": job.get("score"),
            "error": job.get("error"),
            "eta_seconds": job.get("eta_seconds"),
            "pool": job.get("pool"),
            "created_at": job.get("created_at"),
            "started_at": job.get("started_at"),
            "finished_at": job.get("finished_at"),
        }
    )


def wait_text(wait: Json | None) -> str | None:
    if not wait:
        return None
    line = wait["line"]
    return f"{line['before']}{line.get('pool') or ''}{line.get('after') or ''}"


def pool_waits(wait: Json | None) -> list[Json]:
    return [{"pool": item["pool"], "reason": item["reason"]} for item in (wait or {}).get("pools") or []]


def job_view(job: Json) -> Json:
    found = job_brief(job) or {}
    attempts = job.get("attempts") or []
    return present(
        found
        | {
            "attempt": job.get("attempt"),
            "max_attempts": job.get("max_attempts"),
            "attempts": len(attempts) or None,
            "host": job.get("host"),
            "device": job.get("device"),
            "waiting": wait_text(job.get("wait")),
            "pools": pool_waits(job.get("wait")),
            "result": job.get("result"),
        }
    )


def run_view(job: Json) -> Json:
    found = job_brief(job) or {}
    return present(
        found
        | {
            "pause_requested": job.get("pause_requested") or None,
            "checkpoint_pool": job.get("checkpoint_pool"),
            "checkpoint_host": job.get("checkpoint_host"),
        }
    )


NOT_SCORED = "Not scored"


def score_of(version: Json) -> Any:
    score = version.get("score")
    if score is None and version.get("status") == "ready":
        return NOT_SCORED
    return score


def rule_status(promotion: Json | None) -> bool | str | None:
    if promotion is None:
        return None
    return promotion["passed"] if promotion["scored"] else NOT_SCORED


def version_brief(version: Json) -> Json:
    promotion = version.get("promotion")
    return present(
        {
            "version": version["number"],
            "kind": "trained" if version["kind"] == "lora" else "prompt-only",
            "status": version["status"],
            "current": version.get("current"),
            "was_live": version.get("live_at") is not None,
            "score": score_of(version),
            "metric": version.get("main_metric"),
            "passes_rule": rule_status(promotion),
            "dataset_version": version.get("dataset_version_number"),
            "base_model": version.get("base_model") or None,
            "job": job_brief(version.get("job")),
            "note": version.get("note"),
            "created_at": version.get("created_at"),
        }
    )


def mistake_view(mistake: Json) -> Json:
    return {key: short(mistake.get(key)) for key in ("input", "gold", "output")}


def version_view(version: Json) -> Json:
    mistakes = version.get("mistakes") or []
    return present(
        version_brief(version)
        | {
            "held_out": split_view(version.get("held_out")),
            "test_set": split_view(version.get("golden")),
            "latency_p50_ms": version.get("latency_p50_ms"),
            "latency_p95_ms": version.get("latency_p95_ms"),
            "rule": rule_view(version.get("promotion")),
            "base_refusal": version.get("base_refusal"),
            "instructions": short(version.get("instructions")),
            "training": version.get("recipe") or None,
            "mistakes": [mistake_view(item) for item in mistakes[:SHOWN_MISTAKES]],
            "more_mistakes": max(len(mistakes) - SHOWN_MISTAKES, 0) or None,
        }
    )


def contract_view(contract: Json | None) -> Json | None:
    if contract is None:
        return None
    if contract.get("labels"):
        return {"kind": "labels", "labels": contract["labels"]}
    if contract.get("kind") == "json":
        return {"kind": "json", "schema": contract.get("json_schema")}
    return {"kind": "text"}


def custom_view(detail: Json, versions: list[Json]) -> Json:
    dataset_version = detail.get("dataset_version") or {}
    return present(
        {
            "model": detail["slug"],
            "name": detail["name"],
            "kind": "custom",
            "preset": detail.get("preset"),
            "base_model": detail.get("base_model"),
            "deployed": detail.get("deployed"),
            "current_version": detail.get("current_version"),
            "metric": detail.get("main_metric"),
            "score": detail.get("current_score"),
            "dataset": detail.get("dataset"),
            "dataset_version": dataset_version.get("number"),
            "output": contract_view(detail.get("contract")),
            "rule": detail.get("promotion"),
            "instructions": short(detail.get("instructions")),
            "teardown": (detail.get("teardown") or {}).get("label"),
            "versions": [version_brief(version) for version in versions],
        }
    )


def base_view(detail: Json) -> Json:
    return present({key: detail.get(key) for key in BASE_FIELDS} | {"model": detail.get("key"), "kind": "base"})


def model_row(row: Json) -> Json:
    deployment = row.get("deployment") or {}
    activity = row.get("activity") or {}
    return present(
        {
            "model": row["key"],
            "name": row["name"],
            "kind": row.get("kind"),
            "base_model": row.get("base_model"),
            "deployment": deployment.get("state"),
            "pool": deployment.get("pool"),
            "current_version": row.get("current_version"),
            "score": row.get("score"),
            "metric": row.get("metric"),
            "versions": len(row.get("versions") or []) or None,
            "activity": activity.get("label"),
            "active_jobs": row.get("active_jobs") or None,
            "error": row.get("error"),
        }
    )


def dataset_row(dataset: Json) -> Json:
    version = dataset.get("dataset_version") or {}
    return present(
        {
            "dataset": dataset["slug"],
            "name": dataset["name"],
            "rows": dataset.get("rows"),
            "splits": dataset.get("splits"),
            "dataset_version": version.get("number"),
            "models": dataset.get("models"),
            "description": dataset.get("description") or None,
            "error": dataset.get("error"),
        }
    )


def deployment_view(detail: Json) -> Json:
    return present(
        {
            "model": detail.get("slug") or detail.get("key"),
            "deployed": detail.get("deployed"),
            "current_version": detail.get("current_version"),
            "score": detail.get("current_score"),
            "teardown": (detail.get("teardown") or {}).get("label"),
        }
    )


def last_user_text(example: Json) -> str:
    turns = [turn for turn in example.get("messages", []) if turn.get("role") == "user"]
    return turns[-1]["content"] if turns else ""


def row_change(row: Json, metric: str | None) -> float:
    mine = (row.get("version") or {}).get("scores", {})
    theirs = (row.get("live") or {}).get("scores", {})
    if metric is None or metric not in mine or metric not in theirs:
        return 0.0
    return float(mine[metric]) - float(theirs[metric])


def rows_view(answers: Json, shown: int = 3) -> Json:
    metric = answers.get("metric")
    rows = answers.get("examples", [])
    changes = [(row_change(row, metric), row) for row in rows]
    worse = [row for change, row in changes if change < 0]
    return {
        "compared_rows": len(rows),
        "better": sum(1 for change, _ in changes if change > 0),
        "worse": len(worse),
        "same": sum(1 for change, _ in changes if change == 0),
        "worse_examples": [
            {
                "input": short(last_user_text(row)),
                "expected": short(row.get("expected")),
                "answer": short((row.get("version") or {}).get("answer")),
                "other_answer": short((row.get("live") or {}).get("answer")),
            }
            for row in worse[:shown]
        ],
    }
