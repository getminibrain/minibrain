import json
from collections.abc import Sequence
from typing import Any

import pytest

from minibrain.data.fakes import Faker
from minibrain.data.personal import Recogniser
from minibrain.data.sources import ExampleRow, SourceError
from minibrain.data.steps import (
    Applied,
    Context,
    apply_steps,
    checked_steps,
    pieces,
    without_html,
)
from minibrain.tasks.examples import Turn, encode_turns, single, turns_of

KEY = "test-key"


def pair(text: str, label: str) -> ExampleRow:
    return (encode_turns(single(text, label).turns), text, label)


def run(rows: Sequence[ExampleRow], *steps: dict[str, Any], recognisers: Sequence[Recogniser] = ()) -> Applied:
    return apply_steps(rows, checked_steps(list(steps)), Context(faker=Faker(KEY), recognisers=tuple(recognisers)))


def parsed(row: ExampleRow) -> tuple[Turn, ...]:
    found = turns_of(row[0])
    assert found is not None
    return found


def text(row: ExampleRow) -> str:
    assert row[1] is not None
    return row[1]


def test_steps_are_checked_and_put_in_their_fixed_order() -> None:
    found = checked_steps(
        [
            {"step": "dedupe_near"},
            {"step": "pii_scrub", "actions": {"PERSON": "fake"}},
            {"step": "chunk", "size": 500},
            {"step": "strip_html"},
        ]
    )
    assert [item["step"] for item in found] == ["strip_html", "pii_scrub", "chunk", "dedupe_near"]
    assert found[2] == {"step": "chunk", "size": 500, "overlap": 200}
    assert found[3] == {"step": "dedupe_near", "threshold": 0.9}
    with pytest.raises(SourceError, match="listed twice"):
        checked_steps([{"step": "strip_html"}, {"step": "strip_html"}])
    with pytest.raises(SourceError, match="not a built-in step"):
        checked_steps([{"step": "generate_qa"}])
    with pytest.raises(SourceError, match="overlap"):
        checked_steps([{"step": "chunk", "size": 400, "overlap": 300}])
    with pytest.raises(SourceError, match="action for PERSON"):
        checked_steps([{"step": "pii_scrub", "actions": {"PERSON": "hide"}}])
    with pytest.raises(SourceError, match="threshold"):
        checked_steps([{"step": "dedupe_near", "threshold": 0.2}])


def test_strip_html_keeps_the_text_and_leaves_json_answers_alone() -> None:
    assert without_html("<p>Hello <b>there</b> &amp; welcome</p><script>x()</script><p>Bye</p>") == (
        "Hello there & welcome\n\nBye"
    )
    assert without_html("2 < 3 and 5 > 4") == "2 < 3 and 5 > 4"
    answer = json.dumps({"note": "<b>bold</b>"})
    found = run([pair("<div>Order <i>late</i></div>", answer), pair("plain text", "billing")], {"step": "strip_html"})
    assert found.rows[0][1] == "Order late"
    assert parsed(found.rows[0])[0].content == "Order late"
    assert found.rows[0][2] == answer
    assert found.rows[1] == pair("plain text", "billing")
    assert found.changed_by == [("strip_html",), ()]
    assert (found.effects[0].changed, found.effects[0].detail) == (1, "Removed HTML from 1 row.")


def test_chunk_splits_long_inputs_with_overlap_and_keeps_the_answer() -> None:
    words = " ".join(f"word{index:03d}" for index in range(300))
    split = pieces(words, 500, 100)
    assert len(split) > 1 and all(len(piece) <= 500 for piece in split)
    assert all(not piece.startswith(" ") and not piece.endswith(" ") for piece in split)
    assert split[1].split()[0] in split[0]
    assert " ".join(split).count("word299") >= 1
    found = run([pair(words, "long"), pair("short one", "short")], {"step": "chunk", "size": 500, "overlap": 100})
    assert len(found.rows) == len(split) + 1
    assert {row[2] for row in found.rows[:-1]} == {"long"}
    assert found.rows[-1] == pair("short one", "short")
    effect = found.effects[0]
    assert (effect.rows_in, effect.rows_out) == (2, len(split) + 1)
    assert effect.detail == f"Split 1 input longer than 500 characters; 2 rows became {len(split) + 1}."


def test_chunk_splits_only_the_last_user_turn_of_a_chat() -> None:
    turns = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}, {"role": "user"}]
    turns[2]["content"] = "x " * 400
    messages = json.dumps(turns)
    found = run([(messages, "unused", "fine")], {"step": "chunk", "size": 300, "overlap": 0})
    assert len(found.rows) > 1
    for row in found.rows:
        turns = parsed(row)
        assert [turn.content for turn in turns[:2]] == ["hi", "hello"]
        assert len(turns[2].content) <= 300


def test_pii_scrub_masks_fakes_drops_or_keeps_each_kind() -> None:
    rows = [
        pair("Mail ana@corp.io about the refund", "billing"),
        pair("Card 4111 1111 1111 1111 was charged twice", "billing"),
        pair("Call +44 20 7946 0958 today", "account"),
        pair("Customer CUST-004512 again, mail ana@corp.io", "bug"),
    ]
    found = run(
        rows,
        {
            "step": "pii_scrub",
            "actions": {
                "EMAIL_ADDRESS": "fake",
                "CREDIT_CARD": "drop",
                "PHONE_NUMBER": "mask",
                "CUSTOMER_ID": "mask",
            },
        },
        recognisers=[Recogniser("CUSTOMER_ID", r"CUST-\d{6}")],
    )
    texts = [text(row) for row in found.rows]
    assert len(texts) == 3
    fake_email = texts[0].split()[1]
    assert "ana@corp.io" not in " ".join(texts) and "@example." in fake_email
    assert texts[1] == "Call [phone number] today"
    assert texts[2] == f"Customer [customer id] again, mail {fake_email}"
    assert parsed(found.rows[2])[0].content == texts[2]
    assert found.effects[0].detail == (
        "Masked 1 customer id, replaced 2 email addresses with fakes, masked 1 phone number and dropped 1 row."
    )


def test_pii_scrub_keeps_rows_when_every_kind_is_kept() -> None:
    rows = [pair("Mail ana@corp.io", "billing")]
    found = run(rows, {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "keep"}})
    assert found.rows == rows and found.effects[0].detail == "Every kind of personal data is kept."


def test_pii_scrub_says_names_are_not_looked_for_without_presidio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minibrain.data.personal.name_finder", lambda _home: None)
    found = run([pair("John Smith wrote in", "billing")], {"step": "pii_scrub", "actions": {"PERSON": "fake"}})
    assert found.rows[0][1] == "John Smith wrote in"
    assert "Names and places are not looked for" in found.effects[0].detail


def test_dedupe_near_drops_later_near_copies_at_the_threshold() -> None:
    rows = [
        pair("My card was charged twice for the same order last week", "billing"),
        pair("my card was charged twice for the same order last week!", "billing"),
        pair("The app crashes when I open the settings page", "bug"),
        pair("My card was charged twice for the same order last month", "billing"),
    ]
    strict = run(rows, {"step": "dedupe_near", "threshold": 0.95})
    assert [row[1] for row in strict.rows] == [rows[0][1], rows[2][1], rows[3][1]]
    loose = run(rows, {"step": "dedupe_near", "threshold": 0.8})
    assert [row[1] for row in loose.rows] == [rows[0][1], rows[2][1]]
    assert loose.effects[0].detail == "Dropped 2 rows that nearly repeat an earlier one, 80% alike or more."


def test_steps_record_their_settings_and_effect_in_order() -> None:
    rows = [pair("<b>Mail</b> ana@corp.io", "billing"), pair("<b>mail</b> ana@corp.io", "billing")]
    steps = checked_steps(
        [{"step": "strip_html"}, {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "mask"}}, {"step": "dedupe_near"}]
    )
    found = apply_steps(rows, steps, Context(faker=Faker(KEY)))
    assert [row[1] for row in found.rows] == ["Mail [email address]"]
    recorded = found.recorded(steps)
    assert [item["step"] for item in recorded] == ["strip_html", "pii_scrub", "dedupe_near"]
    assert recorded[1]["actions"] == {"EMAIL_ADDRESS": "mask"}
    assert [(item["rows_in"], item["rows_out"]) for item in recorded] == [(2, 2), (2, 2), (2, 1)]


def test_unusable_rows_pass_through_and_still_lose_personal_data() -> None:
    rows: list[ExampleRow] = [(None, "Mail ana@corp.io", None)]
    found = run(rows, {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "mask"}})
    assert found.rows == [(None, "Mail [email address]", None)]


def test_a_kept_kind_never_shields_an_overlapping_one_and_dropping_wins() -> None:
    account = Recogniser("ACCOUNT", r"corp\.io-\d+")
    rows = [pair("Ref ana@corp.io-77 again", "billing")]
    masked = run(
        rows,
        {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "keep", "ACCOUNT": "mask"}},
        recognisers=[account],
    )
    assert "corp.io-77" not in text(masked.rows[0])
    dropped = run(
        rows,
        {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "mask", "ACCOUNT": "drop"}},
        recognisers=[account],
    )
    assert dropped.rows == []


def test_personal_data_is_scrubbed_before_inputs_are_chunked() -> None:
    long = "word " * 38 + "+44 20 7946 0958 soon " + "word " * 40
    found = run(
        [pair(long, "billing")],
        {"step": "chunk", "size": 200, "overlap": 0},
        {"step": "pii_scrub", "actions": {"PHONE_NUMBER": "mask"}},
    )
    assert len(found.rows) > 1
    assert not [row for row in found.rows if "7946" in text(row) or "+44" in text(row)]


def test_a_row_the_patterns_could_not_finish_is_masked_or_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(_text: str, _budget: object) -> None:
        raise TimeoutError

    monkeypatch.setattr("minibrain.data.patterns.scanned", slow)
    rows = [pair("Mail ana@corp.io now", "billing")]
    masked = run(rows, {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "mask"}})
    assert text(masked.rows[0]) == "[personal data]"
    dropped = run(rows, {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "mask", "PHONE_NUMBER": "drop"}})
    assert dropped.rows == []


def test_an_iban_written_with_dashes_gets_a_fake_of_the_same_shape() -> None:
    made = Faker(KEY).fake("IBAN_CODE", "GB82-WEST-1234-5698-7654-32")
    assert len(made) == len("GB82-WEST-1234-5698-7654-32") and made.count("-") == 5 and made[:2] == "GB"
