import time

import pytest

from minibrain.data import patterns
from minibrain.data.personal import masked_text, scanner

SHAPES = (
    "a",
    "1",
    "1-",
    "1.",
    "1 ",
    "+1 ",
    "00",
    "(1)",
    "A1 ",
    "Aa ",
    "1 Aa ",
    "1 Aa Aa ",
    "Aa-",
    "a'",
    "a.",
    "a-",
    "AB12",
    "ab12",
    "1 rue ",
    "Ab",
    "Abstraße ",
    "12345-",
    "\x00 ",
    "a@",
    "@a.",
    "a@b.",
    ".a",
    "1,",
    "1, ",
)
SMALL = 4_000
LARGE = 16_000
TRIES = 3


def scan_seconds(detector: patterns.Detector, text: str) -> float:
    found = []
    for _ in range(TRIES):
        start = time.monotonic()
        detector.hits(text, patterns.Budget(60))
        found.append(time.monotonic() - start)
    return min(found)


def repeated(shape: str, size: int) -> str:
    return shape * (size // len(shape))


@pytest.mark.parametrize("shape", SHAPES, ids=repr)
def test_every_built_in_pattern_reads_hostile_runs_in_linear_time(shape: str) -> None:
    slow = []
    for detector in patterns.DETECTORS:
        small = scan_seconds(detector, repeated(shape, SMALL))
        large = scan_seconds(detector, repeated(shape, LARGE))
        if large > max(0.25, 16 * small) or large > 2.0:
            slow.append(f"{detector.name} {detector.search.pattern[:40]!r}: {small:.2f}s then {large:.2f}s")
    assert slow == []


def test_a_cell_too_slow_to_check_counts_as_personal_data_and_is_masked_whole(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(patterns, "CELL_SECONDS", 0.0)
    assert patterns.has_personal_data("nothing personal here")
    assert patterns.personal_data_masked("nothing personal here") == "[personal data]"
    spans = scanner(names=False).spans(["nothing personal here"])[0]
    assert masked_text("nothing personal here", spans) == "[personal data]"
    assert not patterns.has_personal_data("")


def test_values_glued_together_are_each_found() -> None:
    glued = {
        "+1 415 555 0123+1 415 555 0123": ["phone number", "phone number"],
        "(555) 123-4567(555) 123-4567": ["phone number", "phone number"],
        "x" * 70 + "@example.com": ["email address"],
    }
    for text, names in glued.items():
        found = patterns.matches(text)
        assert [name for name, _ in found] == names, text
        assert "x" not in patterns.personal_data_masked(text)


def test_a_megabyte_without_personal_data_reads_quickly() -> None:
    start = time.monotonic()
    assert not patterns.has_personal_data("a" * 1_000_000)
    assert time.monotonic() - start < patterns.CELL_SECONDS
