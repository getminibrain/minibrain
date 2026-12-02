import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any

from minibrain.ml.checkpoints import PAUSED, SAVED, STATE_FILE, resume_point, step_of
from minibrain.ml.context import PAUSED_EXIT, emit


def paused(*_: Any) -> None:
    emit(PAUSED, "Paused", step=int(os.environ.get("FAKE_JOB_CHECKPOINT", "0")))
    sys.exit(PAUSED_EXIT)


def checkpoint(folder: Path) -> None:
    point = resume_point(folder)
    if point is not None:
        step = step_of(point)
        emit("train.start", f"Resuming training from step {step}", resume=True, resumed_from=step)
    saved = os.environ.get("FAKE_JOB_CHECKPOINT")
    if saved:
        made = folder / f"checkpoint-{saved}"
        made.mkdir(parents=True, exist_ok=True)
        (made / STATE_FILE).write_text("{}")
        emit(SAVED, f"Saved a checkpoint at step {saved}", step=int(saved))


if __name__ == "__main__":
    signal.signal(signal.SIGUSR1, paused)
    spec = json.loads(Path(sys.argv[1]).read_text())
    if spec.get("checkpoints"):
        checkpoint(Path(spec["checkpoints"]))
    emit("train.step", "half way", progress=0.5, step=1, steps=2, loss=1.5, learning_rate=0.0002)
    if os.environ.get("FAKE_JOB_NOISE"):
        print("W1106 15:54:54.156000 56775 redirects.py:35] NOTE: Redirects are currently not supported.", flush=True)
        print('{"not": "ours"}', flush=True)
        print("Traceback (most recent call last):", flush=True)
        print('  File "x.py", line 1, in <module>', flush=True)
        print("ValueError: noisy", flush=True)
    time.sleep(float(os.environ.get("FAKE_JOB_SECONDS", "0")))
    code = int(os.environ.get("FAKE_JOB_EXIT", "0"))
    if code:
        error = os.environ.get("FAKE_JOB_ERROR", "boom")
        emit("job.error", error, "error", retryable=code != 2)
        sys.exit(code)
    out = spec.get("out") or spec.get("adapter_out")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / "adapter_config.json").write_text('{"r": 16}')
    answers = {}
    if spec.get("suite"):
        from minibrain.tasks.general_ability import SUITES, suite_rows

        answers = {suite.key: ["" for _ in suite_rows(suite.key)] for suite in SUITES}
    elif spec.get("version_kind"):
        from minibrain.data.golden_rows import scoring_splits

        found = scoring_splits(spec.get("dataset_version"), spec.get("golden_set"))
        answers = {name: [row.expected for row in rows] for name, rows in found.items()}
    summary: dict[str, object] = {"fake": True}
    if os.environ.get("FAKE_JOB_DEVICE"):
        summary |= {"device": os.environ["FAKE_JOB_DEVICE"], "devices": int(os.environ.get("FAKE_JOB_DEVICES", "1"))}
    result = {"summary": summary, "metrics": {"device": "cpu"}, "answers": answers}
    Path(spec["result"]).write_text(json.dumps(result))
