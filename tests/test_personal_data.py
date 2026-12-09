import json
from pathlib import Path

import pytest

from minibrain.data import personal
from minibrain.data.checks import CheckLimits, Finding, run_checks
from minibrain.data.names_models import MODEL_ENV, names_model
from minibrain.data.personal import (
    Recogniser,
    Scanner,
    checked_recognisers,
    name_finder,
    scanner,
)
from minibrain.data.sources import SourceError

Pairs = list[tuple[str | None, str | None]]

PLAIN: Pairs = [(f"plain ticket number {index}", "bug") for index in range(20)]
FOUND: Pairs = [
    ("Write to ana@corp.io or bo@corp.io about the refund", "billing"),
    ("Card 4111 1111 1111 1111 was charged twice", "billing"),
    ("Customer CUST-004512 cannot sign in", "account"),
    ("Customer CUST-000017 and ana@corp.io again", "account"),
]
ROWS: Pairs = FOUND + PLAIN


def personal_finding(scan: Scanner | None = None, names_later: bool = False) -> Finding:
    found = run_checks(ROWS, None, CheckLimits(), only=("personal_data",), scan=scan, names_later=names_later)
    return next(item for item in found if item.check == "personal_data")


def test_the_report_counts_each_kind_and_highlights_samples() -> None:
    finding = personal_finding(Scanner(recognisers=(Recogniser("CUSTOMER_ID", r"CUST-\d{6}"),)))
    assert (finding.status, finding.rows) == ("warning", 4)
    counted = {entity: (rows, values) for entity, rows, values in finding.entities}
    assert counted == {"EMAIL_ADDRESS": (2, 3), "CUSTOMER_ID": (2, 2), "CREDIT_CARD": (1, 1)}
    assert [entity for entity, _, _ in finding.entities] == ["CUSTOMER_ID", "EMAIL_ADDRESS", "CREDIT_CARD"]
    assert finding.detail.startswith("4 rows contain 2 customer ids, 2 email addresses, 1 card number.")
    assert "Your patterns: CUSTOMER_ID." in finding.detail
    assert finding.detail.endswith("Detection reduces risk and is not a guarantee.")
    first = finding.highlights[0]
    assert [(part.text, part.entity) for part in first] == [
        ("Write to ", None),
        ("ana@corp.io", "EMAIL_ADDRESS"),
        (" or ", None),
        ("bo@corp.io", "EMAIL_ADDRESS"),
        (" about the refund", None),
    ]
    assert finding.examples[0] == "Write to [email address] or [email address] about the refund"
    stored = json.loads(json.dumps(finding.as_dict()))
    assert stored["entities"][0] == {"entity": "CUSTOMER_ID", "label": "customer id", "rows": 2, "values": 2}
    assert stored["highlights"][0][1] == {"text": "ana@corp.io", "entity": "EMAIL_ADDRESS"}


def test_the_fallback_says_names_are_missed_or_looked_for_later() -> None:
    fallback = personal_finding()
    assert "can miss names and addresses" in fallback.detail
    assert {entity for entity, _, _ in fallback.entities} == {"EMAIL_ADDRESS", "CREDIT_CARD"}
    later = personal_finding(names_later=True)
    assert "names and places are looked for when it is saved" in later.detail


def test_highlights_show_a_window_around_long_rows() -> None:
    text = f"{'a' * 300} mail ana@corp.io {'b' * 300}"
    finding = run_checks([(text, "x")], None, CheckLimits(), only=("personal_data",))[-1]
    parts = finding.highlights[0]
    assert parts[0].text == "…" and parts[-1].text == "…"
    assert ("ana@corp.io", "EMAIL_ADDRESS") in [(part.text, part.entity) for part in parts]
    assert sum(len(part.text) for part in parts) < 200


def test_custom_patterns_are_checked() -> None:
    found = checked_recognisers([{"name": "customer id", "pattern": r"CUST-\d{6}"}])
    assert found == (Recogniser("CUSTOMER_ID", r"CUST-\d{6}"),)
    for bad, message in [
        ({"name": "EMAIL_ADDRESS", "pattern": "x"}, "found already"),
        ({"name": "9LIVES", "pattern": "x"}, "starting with a letter"),
        ({"name": "ID", "pattern": "("}, "not a valid regular expression"),
        ({"name": "ID", "pattern": r"\d*"}, "matches empty text"),
    ]:
        with pytest.raises(SourceError, match=message):
            checked_recognisers([bad])
    with pytest.raises(SourceError, match="Two patterns"):
        checked_recognisers([{"name": "ID", "pattern": "a"}, {"name": "id", "pattern": "b"}])


def test_a_pattern_that_runs_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(personal, "MATCH_SECONDS", 0.01)
    slow = Scanner(recognisers=(Recogniser("SLOW", r"(a|aa)+b"),))
    with pytest.raises(SourceError, match="takes too long"):
        slow.spans(["a" * 60])


def test_patterns_work_offline_without_presidio(no_network: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(personal, "name_finder", lambda _home: None)
    found = scanner([Recogniser("CUSTOMER_ID", r"CUST-\d{6}")]).spans(["CUST-004512 wrote from ana@corp.io"])
    assert [span.entity for span in found[0]] == ["CUSTOMER_ID", "EMAIL_ADDRESS"]


def test_no_model_means_no_names_and_nothing_is_downloaded(
    monkeypatch: pytest.MonkeyPatch, no_network: None, tmp_path: Path
) -> None:
    monkeypatch.setenv(MODEL_ENV, "en_core_web_not_installed")
    assert names_model(tmp_path) is None and name_finder(tmp_path) is None
    assert scanner(home=tmp_path).spans(["John Smith lives in Leeds"]) == [[]]
    monkeypatch.delenv(MODEL_ENV)
    assert names_model(tmp_path) is None
    assert not (tmp_path / "pii").exists()


@pytest.mark.pii
def test_presidio_finds_names_and_places_offline(presidio: str, no_network: None) -> None:
    text = "Hi, I am John Smith from London. Mail me at john@corp.io"
    found = scanner().spans([text])[0]
    assert {span.entity for span in found} >= {"PERSON", "LOCATION", "EMAIL_ADDRESS"}
    assert "John Smith" in [text[span.start : span.end] for span in found if span.entity == "PERSON"]


@pytest.mark.pii
def test_presidio_names_in_the_report(presidio: str) -> None:
    rows: Pairs = [("John Smith from London called", "billing"), ("all good", "bug")]
    finding = run_checks(rows, None, CheckLimits(), only=("personal_data",), scan=scanner())[-1]
    assert "PERSON" in {entity for entity, _, _ in finding.entities}
    assert f"Presidio ({presidio})" in finding.detail
