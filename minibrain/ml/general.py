import json
import signal
from pathlib import Path

from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.ml.devices import cap_to_grant, pick_device
from minibrain.ml.evaluate import scored_spec
from minibrain.ml.metal import take_metal_turn
from minibrain.ml.runtime import Runtime
from minibrain.registry.models import VersionKind
from minibrain.registry.service import adapter_name
from minibrain.serve.dialects import answer_text
from minibrain.tasks.general_ability import SUITES, Suite, messages_of, suite_digest, suite_rows

BATCH_SIZE = 8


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
        for start in range(len(answers), len(rows), BATCH_SIZE):
            batch = [self.runtime.render(messages_of(suite.key, row)) for row in rows[start : start + BATCH_SIZE]]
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
