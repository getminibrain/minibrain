import json
import os
import statistics
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from minibrain.data.golden_rows import scoring_splits
from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.providers.chat import ChatAnswer, ChatClient, ChatRequest, Endpoint, ProviderError, with_retries
from minibrain.providers.clients import client_for
from minibrain.serve.structured import unfenced
from minibrain.tasks.contracts import LABEL_FIELD, Contract
from minibrain.tasks.examples import Example
from minibrain.tasks.prompting import Prompting

KEY_ENV = "MINIBRAIN_REFERENCE_KEY"
PARALLEL = 4
LEAST_TOKENS = 4096
REPORT_EVERY = 10
FAILED_SHARE = 0.1
FAILED_FLOOR = 3
SPLITS = ("golden", "eval")


def latency(seconds: list[float]) -> dict[str, float]:
    milliseconds = [value * 1000 for value in seconds]
    if len(milliseconds) < 2:
        value = milliseconds[0] if milliseconds else 0.0
        return {"p50_ms": value, "p95_ms": value}
    return {
        "p50_ms": statistics.median(milliseconds),
        "p95_ms": statistics.quantiles(milliseconds, n=20, method="inclusive")[-1],
    }


def answer_text(contract: Contract, text: str) -> str:
    if contract.labels is None:
        return text
    try:
        value = json.loads(unfenced(text))
    except json.JSONDecodeError:
        return text
    label = value.get(LABEL_FIELD) if isinstance(value, dict) else None
    return label if isinstance(label, str) else text


def request_for(
    prompting: Prompting, example: Example, max_tokens: int, temperature: float | None = None
) -> ChatRequest:
    messages = tuple(
        {"role": str(message["role"]), "content": str(message.get("content") or "")}
        for message in prompting.messages(example.messages())
    )
    return ChatRequest(
        messages=messages, max_tokens=max_tokens, schema=prompting.contract.schema, temperature=temperature
    )


@dataclass
class Tally:
    total: int
    done: int = 0
    failed: int = 0
    truncated: int = 0
    refused: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: list[float] = field(default_factory=list)

    @property
    def allowed_failures(self) -> int:
        return max(FAILED_FLOOR, int(self.total * FAILED_SHARE))

    @property
    def answered(self) -> int:
        return self.done - self.failed

    def usage(self) -> dict[str, Any]:
        return {
            "requests": self.answered,
            "failed": self.failed,
            "truncated": self.truncated,
            "refused": self.refused,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }


class Answering:
    event = "score.progress"
    noun = "rows"
    temperature: float | None = None

    def __init__(self, client: ChatClient, prompting: Prompting, max_tokens: int, total: int) -> None:
        self.client = client
        self.prompting = prompting
        self.max_tokens = max_tokens
        self.tally = Tally(total=max(total, 1))
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.fatal: ProviderError | None = None

    def add(self, answer: ChatAnswer) -> None:
        tally = self.tally
        tally.prompt_tokens += answer.prompt_tokens
        tally.completion_tokens += answer.completion_tokens
        tally.seconds.append(answer.seconds)
        tally.truncated += int(answer.truncated)
        tally.refused += int(answer.refused)

    def counted(self, answer: ChatAnswer | None, error: ProviderError | None) -> None:
        with self.lock:
            tally = self.tally
            tally.done += 1
            if answer is not None:
                self.add(answer)
            if error is not None:
                tally.failed += 1
                if tally.failed > tally.allowed_failures:
                    self.stopped(error)
            if tally.done % REPORT_EVERY == 0 or tally.done == tally.total:
                emit(
                    self.event,
                    f"Answered {tally.done} of {tally.total} {self.noun}",
                    progress=tally.done / tally.total,
                    done=tally.done,
                    total=tally.total,
                    failed=tally.failed,
                )

    def stopped(self, error: ProviderError) -> None:
        if self.fatal is None:
            self.fatal = error
        self.stop.set()

    def one(self, example: Example) -> str:
        if self.stop.is_set():
            return ""
        request = request_for(self.prompting, example, self.max_tokens, self.temperature)
        self.paced()
        try:
            answer = with_retries(lambda: self.client.chat(request))
        except ProviderError as error:
            if error.fatal or error.retry:
                self.stopped(error)
            else:
                self.counted(None, error)
            return ""
        self.counted(answer, None)
        return answer_text(self.prompting.contract, answer.text)

    def paced(self) -> None:
        return

    def all(self, examples: list[Example]) -> list[str]:
        with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
            return list(pool.map(self.one, examples))

    def outcome(self) -> None:
        error = self.fatal
        if error is None:
            return
        if error.retry:
            raise RuntimeError(str(error))
        if error.fatal:
            raise FinalError(str(error))
        failed, allowed = self.tally.failed, self.tally.allowed_failures
        raise FinalError(f"{failed} rows failed, more than {allowed}; the last: {error}")


def endpoint_of(spec: JobSpec) -> Endpoint:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise FinalError("the reference model's key was not handed to this job")
    raw = spec.raw
    return Endpoint(
        provider=str(raw["provider"]),
        base_url=str(raw["base_url"]),
        model=str(raw["provider_model"]),
        key=key,
        region=str(raw.get("region") or ""),
    )


def main(spec: JobSpec) -> None:
    endpoint = endpoint_of(spec)
    prompting = Prompting.from_dict(spec.raw["prompting"])
    found = scoring_splits(spec.optional_path("dataset_version"), spec.optional_path("golden_set"))
    splits = {name: found[name] for name in SPLITS}
    total = sum(len(rows) for rows in splits.values())
    max_tokens = max(int(spec.raw.get("answer_tokens") or 0), LEAST_TOKENS)
    client = client_for(endpoint)
    answering = Answering(client, prompting, max_tokens, total)
    emit("reference.start", f"Sending {total} rows to {endpoint.label} ({endpoint.model}) at {endpoint.host}")
    try:
        answers = {name: answering.all(rows) for name, rows in splits.items()}
    finally:
        client.close()
    answering.outcome()
    tally = answering.tally
    write_result(spec, {"answers": answers, "usage": tally.usage(), "latency": latency(tally.seconds)})
    emit(
        "reference.done",
        f"{endpoint.label} answered {tally.answered} of {tally.total} rows",
        progress=1.0,
        usage=tally.usage(),
    )


if __name__ == "__main__":
    run_child(main)
