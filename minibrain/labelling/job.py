import threading
import time
from collections.abc import Callable

from minibrain.ml.context import JobSpec, emit, run_child, write_result
from minibrain.providers.chat import ChatClient
from minibrain.providers.clients import client_for
from minibrain.references.job import LEAST_TOKENS, Answering, endpoint_of
from minibrain.tasks.examples import single
from minibrain.tasks.graders import latency
from minibrain.tasks.prompting import Prompting

SAMPLED_TEMPERATURE = 1.0
PER_MINUTE = 120
MINUTE = 60.0


class Pace:
    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.gap = MINUTE / max(per_minute, 1)
        self.clock = clock
        self.sleep = sleep
        self.next_at = 0.0
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            moment = self.clock()
            start = max(moment, self.next_at)
            self.next_at = start + self.gap
        if start > moment:
            self.sleep(start - moment)


class Labelling(Answering):
    event = "label.progress"
    noun = "requests"

    def __init__(
        self, client: ChatClient, prompting: Prompting, max_tokens: int, total: int, samples: int, pace: Pace
    ) -> None:
        super().__init__(client, prompting, max_tokens, total)
        self.temperature = SAMPLED_TEMPERATURE if samples > 1 else None
        self.pace = pace

    def paced(self) -> None:
        self.pace.wait()


def grouped(answers: list[str], samples: int) -> list[list[str]]:
    return [answers[index : index + samples] for index in range(0, len(answers), samples)]


def main(spec: JobSpec) -> None:
    endpoint = endpoint_of(spec)
    prompting = Prompting.from_dict(spec.raw["prompting"])
    inputs = [str(text) for text in spec.raw["inputs"]]
    samples = max(1, int(spec.raw.get("samples") or 1))
    per_minute = int(spec.raw.get("per_minute") or PER_MINUTE)
    max_tokens = max(int(spec.raw.get("answer_tokens") or 0), LEAST_TOKENS)
    examples = [single(text, "") for text in inputs for _ in range(samples)]
    client = client_for(endpoint)
    labelling = Labelling(client, prompting, max_tokens, len(examples), samples, Pace(per_minute))
    emit(
        "label.start",
        f"Sending {len(inputs)} rows, {samples} times each, to {endpoint.label} ({endpoint.model}) at {endpoint.host}",
    )
    try:
        answers = labelling.all(examples)
    finally:
        client.close()
    labelling.outcome()
    tally = labelling.tally
    result = {"answers": grouped(answers, samples), "usage": tally.usage(), "latency": latency(tally.seconds)}
    write_result(spec, result)
    emit("label.done", f"{endpoint.label} answered {tally.answered} of {tally.total} requests", progress=1.0)


if __name__ == "__main__":
    run_child(main)
