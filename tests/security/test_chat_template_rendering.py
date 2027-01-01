import os
import re
import time
from collections.abc import Iterator
from dataclasses import replace
from types import SimpleNamespace
from typing import cast

import pytest

from minibrain.api import rebase_runs
from minibrain.base_models import QWEN3_0_6B
from minibrain.registry.models import BaseModel
from minibrain.retrieval.reader_process import TOO_LARGE, Reader, ReaderFailed
from minibrain.serve.rendering import TemplateText
from minibrain.settings import Settings

ENDLESS = "{% for i in range(100000) %}{% for j in range(100000) %}{{ i }}{% endfor %}{% endfor %}"
PLAIN = (
    "{% for message in messages %}<|im_start|>{{ message['role'] }}\n{{ message['content'] }}<|im_end|>\n"
    "{% endfor %}{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}"
)
HUGE = "{{ 'a' * 10 ** 18 }}"
ESCAPE = "{{ ''.__class__.__mro__[1].__subclasses__() }}"


@pytest.fixture
def reader() -> Iterator[Reader]:
    found = Reader(seconds=3)
    try:
        yield found
    finally:
        found.stop()


def spec() -> dict[str, object]:
    return replace(QWEN3_0_6B, path=None).as_dict()


def test_a_template_that_never_ends_is_stopped_outside_the_coordinator(reader: Reader) -> None:
    started = time.monotonic()
    with pytest.raises(ReaderFailed):
        reader.template_problem(ENDLESS, {}, spec())
    assert time.monotonic() - started < 15
    assert reader.process is None or reader.process.pid != os.getpid()


def test_a_template_renders_in_the_child_and_the_child_is_reused(reader: Reader) -> None:
    assert reader.template_problem(PLAIN, {}, spec()) is None
    first = reader.process
    assert first is not None and first.pid != os.getpid()
    assert reader.template_problem(PLAIN, {}, spec()) is None
    assert reader.process is first


def test_a_template_that_runs_out_of_memory_is_stopped_with_the_reason(reader: Reader) -> None:
    with pytest.raises(ReaderFailed, match=re.escape(TOO_LARGE)):
        reader.template_problem(HUGE, {}, spec())


def test_a_template_never_reaches_python_internals(reader: Reader) -> None:
    problem = reader.template_problem(ESCAPE, {}, spec())
    assert problem is not None and "is unsafe" in problem


def test_the_rebase_check_renders_templates_in_the_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rebase_runs, "base_template", lambda settings, model: TemplateText(ENDLESS))
    monkeypatch.setattr(rebase_runs, "spec_for", lambda settings, model: replace(QWEN3_0_6B, path=None))
    stopped = Reader(seconds=3)
    monkeypatch.setattr(rebase_runs, "shared_reader", lambda: stopped)
    hostile = cast(BaseModel, SimpleNamespace(name="Hostile"))
    try:
        found = rebase_runs.template_problem(cast(Settings, None), hostile)
    finally:
        stopped.stop()
    assert found == "Hostile's chat template could not be rendered within 120 seconds and 2 GiB"
