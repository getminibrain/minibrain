import json
import signal
from pathlib import Path
from typing import Any

import torch

from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.ml.devices import cap_to_grant, pick_device
from minibrain.ml.evaluate import scored_spec
from minibrain.ml.metal import take_metal_turn
from minibrain.ml.planner import Shape
from minibrain.ml.runtime import Runtime
from minibrain.models.gpus import granted_budget
from minibrain.models.rules import shape_of
from minibrain.registry.models import VersionKind
from minibrain.registry.service import adapter_name
from minibrain.serve.dialects import answer_text
from minibrain.tasks.general_ability import SUITES, Suite, messages_of, suite_digest, suite_rows

BATCH_SIZE = 8
MOST_ROWS = 64
PROMPT_TOKENS = 512
CACHE_BYTES = 2
ROOM_SHARE = 0.5


def free_bytes() -> int:
    free, _ = torch.cuda.mem_get_info()
    budget = granted_budget()
    return free if budget is None else min(free, budget - torch.cuda.memory_reserved())


def rows_at_once(config: dict[str, Any], answer_tokens: int) -> int:
    shape = Shape.from_dict(shape_of(config))
    if shape is None:
        return BATCH_SIZE
    per_row = 2 * shape.layers * shape.kv_dim * CACHE_BYTES * (PROMPT_TOKENS + answer_tokens)
    fits = int(free_bytes() * ROOM_SHARE) // per_row
    return max(BATCH_SIZE, min(MOST_ROWS, fits))


def rows_for(runtime: Runtime, answer_tokens: int) -> int:
    if runtime.device != "cuda":
        return BATCH_SIZE
    return rows_at_once(runtime.model.config.to_dict(), answer_tokens)


class Answering:
    def __init__(self, spec: JobSpec, runtime: Runtime) -> None:
        self.runtime = runtime
        self.total = sum(len(suite_rows(suite.key)) for suite in SUITES)
        self.saved = spec.optional_path("answers")
        self.answers = saved_answers(self.saved)
        self.done = sum(len(rows) for rows in self.answers.values())
        self.adapter: str | None = None
        adapter_dir = spec.optional_path("adapter")
        if spec.raw["version_kind"] == VersionKind.LORA and adapter_dir is not None:
            self.adapter = adapter_name(spec.raw["slug"], int(spec.raw["number"]))
            runtime.ensure_adapter(self.adapter, adapter_dir)

    def keep(self) -> None:
        if self.saved is None:
            return
        staged = self.saved.with_suffix(".part")
        staged.write_text(json.dumps({"suite": suite_digest(), "answers": self.answers}))
        staged.replace(self.saved)

    def suite(self, suite: Suite) -> list[str]:
        rows = suite_rows(suite.key)
        answers = self.answers.setdefault(suite.key, [])
        size = rows_for(self.runtime, suite.answer_tokens)
        for start in range(len(answers), len(rows), size):
            batch = [self.runtime.render(messages_of(suite.key, row)) for row in rows[start : start + size]]
            found = self.runtime.generate(batch, self.adapter, suite.answer_tokens, suite.choices)
            answers += [answer_text(self.runtime.spec, completion.text, bool(suite.choices)) for completion in found]
            self.keep()
            self.done += len(batch)
            emit(
                "general.progress",
                f"{suite.label}: answered {self.done} of {self.total} rows",
                progress=self.done / max(self.total, 1),
                done=self.done,
                total=self.total,
            )
        return answers


def saved_answers(path: Path | None) -> dict[str, list[str]]:
    if path is None or not path.is_file():
        return {}
    found = json.loads(path.read_text())
    return dict(found["answers"]) if found.get("suite") == suite_digest() else {}


def main(spec: JobSpec) -> None:
    wanted = str(spec.raw.get("suite") or "")
    if wanted != suite_digest():
        raise FinalError("this worker carries another release's general set; update it to the coordinator's release")
    take_metal_turn(pick_device())
    runtime = Runtime(scored_spec(spec))
    answering = Answering(spec, runtime)
    if answering.done:
        emit("general.resumed", f"Carrying on from row {answering.done} of {answering.total}", done=answering.done)
    answers = {suite.key: answering.suite(suite) for suite in SUITES}
    write_result(spec, {"answers": answers, "suite": wanted, "device": runtime.device})
    emit("general.done", f"Answered {answering.done} rows on {runtime.device}", progress=1.0, device=runtime.device)


if __name__ == "__main__":
    signal.signal(signal.SIGUSR1, signal.SIG_DFL)
    cap_to_grant()
    run_child(main)
