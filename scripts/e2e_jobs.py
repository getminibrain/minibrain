import math
import time
from pathlib import Path
from typing import Any

from minibrain.data.golden_rows import scoring_splits
from minibrain.ml.context import JobSpec, emit, run_child, write_result
from minibrain.models.transfer import Target
from minibrain.registry.models import VersionKind
from minibrain.tasks.general_ability import SUITES, suite_rows

ACCURACY = {VersionKind.PROMPT: 0.6, VersionKind.LORA: 0.9}
MEASURED_BY_DISTINCT_ANSWERS = {
    6: {VersionKind.PROMPT: 0.6667},
    10: {VersionKind.PROMPT: 0.5534, VersionKind.LORA: 0.94},
    75: {VersionKind.PROMPT: 0.8445},
    77: {VersionKind.PROMPT: 0.428, VersionKind.LORA: 0.836},
}
TRAIN_STEPS = 110
STEP_SECONDS = 0.01
STEPS_PER_EPOCH = 55
EVAL_EVERY = 11
WARMUP_STEPS = 6
PEAK_LEARNING_RATE = 2e-4
SECONDS_PER_STEP = 2.4
TOKENS_PER_SECOND = 5200
TRAIN_MEMORY_BYTES = 4_600_000_000
GENERAL_RIGHT = {"maths": 0.45, "knowledge": 0.52}
LETTERS = "ABCD"
DEVICE = "cuda"
DEVICE_NAME = "NVIDIA L40S"
LATENCY = {VersionKind.PROMPT: (214.0, 295.0), VersionKind.LORA: (52.0, 72.0)}
PROMPT_TOKENS = {VersionKind.PROMPT: 240, VersionKind.LORA: 44}
SECONDS_PER_ANSWER = {VersionKind.PROMPT: 0.05, VersionKind.LORA: 0.006}
ANSWER_TOKENS = 3


def placeholder(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        if path.suffix == ".json" and size >= 2:
            stream.write(b"{}" + b" " * (size - 2))
        else:
            stream.truncate(size)


def download(spec: JobSpec) -> None:
    target = Target.of(spec)
    files: list[dict[str, Any]] = spec.raw["files"]
    for index, entry in enumerate(files, start=1):
        placeholder(target.out / str(entry["path"]), int(entry["size"]))
        emit("download.file", f"Wrote {entry['path']}", progress=index / len(files))
    revision = spec.raw["revision"]
    target.finish({"repo": spec.raw["repo"], "revision": revision, "files": files})
    size = sum(int(entry["size"]) for entry in files)
    write_result(spec, {"files": files, "size_bytes": size, "revision": revision})


def learning_rate(step: int) -> float:
    if step <= WARMUP_STEPS:
        return PEAK_LEARNING_RATE * step / WARMUP_STEPS
    done = (step - WARMUP_STEPS) / (TRAIN_STEPS - WARMUP_STEPS)
    return PEAK_LEARNING_RATE * 0.5 * (1 + math.cos(math.pi * done))


def step_metrics(step: int) -> dict[str, Any]:
    return {
        "epoch": round(step / STEPS_PER_EPOCH, 4),
        "loss": round(0.32 + 1.85 * math.exp(-step / 9) + 0.04 * math.sin(step * 1.7), 4),
        "learning_rate": round(learning_rate(step), 10),
        "grad_norm": round(0.4 + 1.2 * math.exp(-step / 12) + 0.05 * math.cos(step), 4),
        "tokens_per_second": round(TOKENS_PER_SECOND + 80 * math.sin(step), 1),
        "memory_bytes": TRAIN_MEMORY_BYTES,
        "eta_seconds": round((TRAIN_STEPS - step) * SECONDS_PER_STEP, 1),
        "elapsed_seconds": round(step * SECONDS_PER_STEP, 1),
    }


def train(spec: JobSpec) -> None:
    for step in range(1, TRAIN_STEPS + 1):
        time.sleep(STEP_SECONDS)
        metrics = step_metrics(step)
        message = f"Step {step} of {TRAIN_STEPS}: loss {metrics['loss']:.4f}"
        emit("train.step", message, progress=step / TRAIN_STEPS, step=step, steps=TRAIN_STEPS, **metrics)
        if step % EVAL_EVERY == 0:
            held_out = round(0.4 + 1.7 * math.exp(-step / 10), 4)
            emit("train.eval", f"Held-out loss {held_out:.4f} at step {step}", step=step, eval_loss=held_out)
    out = spec.path("adapter_out")
    out.mkdir(parents=True, exist_ok=True)
    (out / "adapter_config.json").write_text('{"r": 16}')
    final = step_metrics(TRAIN_STEPS)
    summary = {"device": DEVICE, "devices": 1, "train_seconds": final["elapsed_seconds"], "train_loss": final["loss"]}
    write_result(spec, {"summary": summary})
    emit("train.done", "Trained", progress=1.0)


def answers_at(rows: list[Any], labels: list[str], accuracy: float) -> list[str]:
    right = round(len(rows) * accuracy)
    wrong = (next((label for label in labels if label != row.expected), "") for row in rows)
    return [row.expected if index < right else miss for index, (row, miss) in enumerate(zip(rows, wrong, strict=True))]


def device_time(spec: JobSpec, kind: VersionKind, requests: int, prompt_tokens: int) -> dict[str, Any]:
    return {
        "source": "device_time",
        "pool": spec.raw.get("pool"),
        "device": DEVICE,
        "device_name": DEVICE_NAME,
        "batch_size": 1,
        "requests": requests,
        "device_seconds": requests * SECONDS_PER_ANSWER.get(kind, SECONDS_PER_ANSWER[VersionKind.PROMPT]),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": ANSWER_TOKENS,
    }


def evaluate(spec: JobSpec) -> None:
    kind = VersionKind(spec.raw["version_kind"])
    splits = scoring_splits(spec.optional_path("dataset_version"), spec.optional_path("golden_set"))
    labels = sorted({row.expected for rows in splits.values() for row in rows})
    known = MEASURED_BY_DISTINCT_ANSWERS.get(len(labels), ACCURACY)
    accuracy = known.get(kind, known[VersionKind.PROMPT])
    answers = {name: answers_at(rows, labels, accuracy) for name, rows in splits.items()}
    prompt_tokens = PROMPT_TOKENS.get(kind, PROMPT_TOKENS[VersionKind.PROMPT])
    cost = device_time(spec, kind, len(splits["eval"]), prompt_tokens)
    p50, p95 = LATENCY.get(kind, LATENCY[VersionKind.PROMPT])
    timing = {"latency": {"p50_ms": p50, "p95_ms": p95}, "device": DEVICE, "decoding": "constrained"}
    metrics = timing | {"prompt_tokens": prompt_tokens, "cost": cost}
    write_result(spec, {"metrics": metrics, "answers": answers})
    emit("score.done", f"Answered {sum(len(rows) for rows in splits.values())} rows", progress=1.0)


def general_answer(key: str, row: dict[str, Any], right: bool) -> str:
    if key == "instructions":
        return str(row["prompt"]).lower().replace(",", "")
    if right:
        return str(row["answer"])
    return "0" if key == "maths" else next(letter for letter in LETTERS if letter != row["answer"])


def general(spec: JobSpec) -> None:
    answers: dict[str, list[str]] = {}
    for suite in SUITES:
        rows = suite_rows(suite.key)
        right = round(len(rows) * GENERAL_RIGHT.get(suite.key, 1.0))
        answers[suite.key] = [general_answer(suite.key, row, index < right) for index, row in enumerate(rows)]
    write_result(spec, {"answers": answers, "suite": spec.raw["suite"], "device": DEVICE})
    emit("general.done", "Answered the general ability suites", progress=1.0)


def main(spec: JobSpec) -> None:
    if "suite" in spec.raw:
        general(spec)
    elif "adapter_out" in spec.raw:
        train(spec)
    elif "version_kind" in spec.raw:
        evaluate(spec)
    else:
        download(spec)


if __name__ == "__main__":
    run_child(main)
