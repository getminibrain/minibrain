import hashlib

from minibrain.data.checks import TOO_MUCH_TEXT, CheckLimits, Finding, blocking, run_checks
from minibrain.data.patterns import masked, matches
from minibrain.data.splits import Row, clean, split
from minibrain.tasks.examples import Example, Turn, encode_turns, single
from tests.conftest import Harness, tickets_csv


def by_check(findings: list[Finding]) -> dict[str, Finding]:
    return {finding.check: finding for finding in findings}


def labelled(count: int, labels: int = 4) -> list[tuple[str | None, str | None]]:
    return [(f"message number {index}", f"label {index % labels}") for index in range(count)]


def examples_of(rows: list[tuple[str | None, str | None]]) -> list[Row]:
    return [(encode_turns(single(text, label).turns), text, label) for text, label in rows if text and label]


def distinct(count: int) -> list[tuple[str | None, str | None]]:
    return [
        (f"case {hashlib.sha256(str(index).encode()).hexdigest()[:24]}", f"label {index % 4}") for index in range(count)
    ]


def test_clean_rows_pass_every_check() -> None:
    rows = distinct(200)
    found = by_check(run_checks(rows, split(clean(examples_of(rows))), CheckLimits()))
    assert {name: finding.status for name, finding in found.items()} == {
        "empty": "ok",
        "single_label": "ok",
        "duplicates": "ok",
        "conflicts": "ok",
        "balance": "ok",
        "leakage": "ok",
        "length": "ok",
        "personal_data": "ok",
        "near_duplicates": "ok",
    }
    assert "can miss names and addresses" in found["personal_data"].detail


def test_hard_stops_block_an_empty_or_single_label_dataset() -> None:
    empty = by_check(run_checks([("", "a"), (None, None)], None, CheckLimits()))
    assert empty["empty"].status == "blocked"
    single = by_check(run_checks([(f"row {index}", "billing") for index in range(150)], None, CheckLimits()))
    assert single["single_label"].status == "blocked" and "'billing'" in single["single_label"].detail


def test_too_few_rows_block_with_the_minimum_and_the_count() -> None:
    rows = [*labelled(6), ("message number 1", "label 1")]
    found = by_check(run_checks(rows, None, CheckLimits()))["empty"]
    assert (found.status, found.title, found.count) == ("blocked", "Too few rows to train on", 6)
    assert found.detail == (
        "6 rows are left after removing empty and repeated inputs; training and scoring need at least 10."
    )
    assert blocking([found]) is None
    assert by_check(run_checks(labelled(150), None, CheckLimits(), examples=9))["empty"].status == "blocked"


def test_few_rows_warn_that_scores_are_rough() -> None:
    found = by_check(run_checks(labelled(60), None, CheckLimits()))["empty"]
    assert (found.status, found.title, found.count) == ("warning", "Few rows to train on", 60)
    assert "scores on so few held-out rows are rough" in found.detail
    assert by_check(run_checks(labelled(100), None, CheckLimits()))["empty"].status == "ok"


def test_duplicates_conflicts_and_lengths_are_counted() -> None:
    extra: list[tuple[str | None, str | None]] = [
        ("message number 1", "label 1"),
        ("message number 2", "label 0"),
        ("", "label 3"),
        ("x" * 9000, "label 2"),
    ]
    found = by_check(run_checks(labelled(120) + extra, None, CheckLimits()))
    assert (found["duplicates"].status, found["duplicates"].count) == ("warning", 2)
    assert (found["conflicts"].status, found["conflicts"].count) == ("warning", 1)
    assert found["conflicts"].examples == ("message number 2 → label 0, label 2",)
    assert (found["length"].status, found["length"].count) == ("warning", 2)
    assert found["leakage"].status == "skipped"


def test_balance_uses_the_configured_limits() -> None:
    rows = [(f"common {index}", "common") for index in range(190)] + [(f"rare {index}", "rare") for index in range(5)]
    strict = by_check(run_checks(rows, None, CheckLimits()))["balance"]
    assert strict.status == "warning"
    assert "97% of rows" in strict.detail and "fewer than 10 rows" in strict.detail
    loose = by_check(run_checks(rows, None, CheckLimits(majority_share=0.99, min_label_rows=5)))["balance"]
    assert loose.status == "ok"


def test_training_keeps_the_first_of_inputs_that_differ_only_in_surrounding_spaces() -> None:
    rows = [*labelled(120), ("\nmessage number 3", "label 3"), ("message number 4  ", "label 0")]
    found = by_check(run_checks(rows, None, CheckLimits()))["duplicates"]
    assert found.count == 2
    assert len(clean(examples_of(rows))) == 120


def test_balance_names_the_majority_label_as_written() -> None:
    rows = [(f"spam {index}", "Spam") for index in range(95)] + [(f"ham {index}", "Ham") for index in range(5)]
    detail = by_check(run_checks(rows, None, CheckLimits()))["balance"].detail
    assert detail.startswith("'Spam' is 95% of rows")


def test_leakage_finds_test_rows_that_differ_only_in_case_and_punctuation() -> None:
    rows = labelled(300)
    splits = split(clean(examples_of(rows)))
    held_out = splits["golden"][0]
    splits["train"].append(Example(turns=(Turn("user", held_out.input.upper() + "!"),), expected=held_out.expected))
    found = by_check(run_checks(rows, splits, CheckLimits()))["leakage"]
    assert (found.status, found.count) == ("warning", 1)


def test_personal_data_is_found_by_pattern_and_masked() -> None:
    extra: list[tuple[str | None, str | None]] = [
        ("write to jane.doe@example.com please", "label 1"),
        ("card 4111 1111 1111 1111 was charged", "label 2"),
        ("card 4111 1111 1111 1112 is not a real card", "label 2"),
        ("pay into GB82 WEST 1234 5698 7654 32", "label 3"),
        ("call me on +44 20 7946 0958", "label 0"),
        ("order 12345 from 2025-01-15", "label 0"),
    ]
    found = by_check(run_checks(labelled(100) + extra, None, CheckLimits()))["personal_data"]
    assert (found.status, found.count) == ("warning", 4)
    assert "1 email address" in found.detail and "1 card number" in found.detail and "1 IBAN" in found.detail
    assert "jane.doe" not in " ".join(found.examples)
    assert "write to [email address] please" in found.examples


def test_turned_off_checks_report_off_and_hard_stops_still_apply() -> None:
    rows = [(f"row {index}", "only") for index in range(150)]
    found = by_check(run_checks(rows, None, CheckLimits(off=("balance", "personal_data"))))
    assert (found["balance"].status, found["personal_data"].status) == ("off", "off")
    assert found["single_label"].status == "blocked"


def dataset(harness: Harness, sql: str | None = None) -> None:
    source = harness.client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(), "text/csv")}).json()
    body: dict[str, object] = {"name": "Tickets", "source_id": source["id"]}
    if sql is not None:
        body["sql"] = sql
    assert harness.client.post("/api/datasets", json=body).status_code == 201


def report_of(response: dict) -> dict[str, dict]:
    return {item["check"]: item for item in response["checks"]}


def test_a_version_carries_its_report_and_hard_stops_refuse_it(harness: Harness) -> None:
    dataset(harness)
    report = report_of(harness.client.post("/api/datasets/tickets/versions").json())
    assert report["duplicates"]["status"] == "ok" and report["leakage"]["status"] == "ok"
    single = {"sql": "SELECT text AS input, 'billing' AS label FROM tickets"}
    refused = harness.client.put("/api/datasets/tickets/mapping", json=single)
    assert refused.status_code == 409 and refused.json()["detail"].startswith("Only one label")
    assert harness.client.get("/api/datasets/tickets").json()["mapping"]["sql"] != single["sql"]
    harness.client.put("/api/settings/data", json={"checks_off": ["duplicates", "balance"]})
    assert harness.client.put("/api/datasets/tickets/mapping", json=single).status_code == 409


def test_dismissed_warnings_return_when_their_result_changes(harness: Harness) -> None:
    dataset(
        harness, "SELECT text AS input, category AS label FROM tickets UNION ALL SELECT 'ticket 1 about bug', 'bug'"
    )
    duplicate = report_of(harness.client.post("/api/datasets/tickets/versions").json())["duplicates"]
    assert (duplicate["status"], duplicate["dismissed"]) == ("warning", False)
    dismissed = harness.client.put(
        "/api/datasets/tickets/checks/duplicates/dismissal", json={"signature": duplicate["signature"]}
    )
    assert dismissed.status_code == 204
    latest = report_of(harness.client.get("/api/datasets/tickets").json()["dataset_version"])
    assert latest["duplicates"]["dismissed"] is True
    harness.client.put(
        "/api/datasets/tickets/mapping",
        json={
            "sql": "SELECT text AS input, category AS label FROM tickets "
            "UNION ALL SELECT 'ticket 1 about bug', 'bug' UNION ALL SELECT 'ticket 2 about account', 'account'"
        },
    )
    again = report_of(harness.client.post("/api/datasets/tickets/versions").json())
    assert again["duplicates"]["dismissed"] is False and again["duplicates"]["count"] == 2
    assert harness.client.delete("/api/datasets/tickets/checks/duplicates/dismissal").status_code == 204
    settings = harness.client.put("/api/settings/data", json={"majority_share": 0.6, "min_label_rows": 3}).json()
    assert (settings["majority_share"], settings["min_label_rows"]) == (0.6, 3)
    assert harness.client.put("/api/settings/data", json={"checks_off": ["nonsense"]}).status_code == 422


def test_free_text_answers_skip_the_label_checks() -> None:
    rows: list[tuple[str | None, str | None]] = [(f"question {index}", f"answer {index}") for index in range(120)]
    found = by_check(run_checks(rows, None, CheckLimits(), labelled=False))
    assert "single_label" not in found
    assert found["balance"].status == "skipped"


def test_findings_say_how_many_rows_they_touch_and_list_them_as_a_table() -> None:
    extra: list[tuple[str | None, str | None]] = [
        ("message number 1", "label 1"),
        ("message number 2", "label 0"),
        ("", "label 3"),
        ("x" * 9000, "label 2"),
        ("write to jane.doe@example.com please", "label 1"),
    ]
    found = by_check(run_checks(labelled(120) + extra, None, CheckLimits()))
    duplicates, conflicts, length = found["duplicates"], found["conflicts"], found["length"]
    assert (duplicates.rows, duplicates.handled, duplicates.columns) == (4, True, ("Input", "Rows"))
    assert duplicates.table == (("message number 1", "2"), ("message number 2", "2"))
    assert (conflicts.rows, conflicts.handled) == (2, False)
    assert conflicts.table == (("message number 2", "label 0, label 2"),)
    assert (length.title, length.rows, length.handled, length.columns) == (
        "Empty or long inputs",
        2,
        False,
        ("Input", "Tokens"),
    )
    assert length.table[0][1] == "~2,250"
    personal = found["personal_data"]
    assert (personal.rows, personal.table) == (1, (("write to [email address] please", "email address"),))
    assert personal.as_dict()["table"] == [["write to [email address] please", "email address"]]


def test_empty_inputs_alone_are_handled_by_training() -> None:
    found = by_check(run_checks([*labelled(120), ("", "label 3"), (None, "label 1")], None, CheckLimits()))["length"]
    assert (found.status, found.title, found.rows, found.handled) == ("warning", "Empty inputs", 2, True)


def test_balance_lists_rare_labels_smallest_first_and_the_majority_label() -> None:
    rows = [(f"common {index}", "common") for index in range(190)]
    rows += [(f"rare {index}", "rare") for index in range(5)] + [("odd one", "odd")]
    found = by_check(run_checks(rows, None, CheckLimits()))["balance"]
    assert found.columns == ("Label", "Rows")
    assert found.table == (("common", "190"), ("odd", "1"), ("rare", "5"))
    assert found.rows == 6


def test_quick_checks_skip_personal_data_over_the_text_budget() -> None:
    rows = labelled(120)
    found = by_check(run_checks(rows, None, CheckLimits(), text_budget=100))["personal_data"]
    assert (found.status, found.detail) == ("skipped", TOO_MUCH_TEXT)
    assert by_check(run_checks(rows, None, CheckLimits(), text_budget=10**6))["personal_data"].status == "ok"


PERSONAL_TEXTS = (
    "IBAN DE89370400440532013000 EUR",
    "IBAN DE89 3704 0044 0532 0130 00 BIC COBADEFFXXX",
    "4111 1111 1111 1111 2 items",
    "order 12 4111 1111 1111 1111",
    "Order 1700000000000 shipped",
)


def test_personal_data_tries_shorter_matches_before_giving_up() -> None:
    found = {text: matches(text) for text in PERSONAL_TEXTS}
    assert {text: [name for name, _ in hits] for text, hits in found.items()} == {
        "IBAN DE89370400440532013000 EUR": ["IBAN"],
        "IBAN DE89 3704 0044 0532 0130 00 BIC COBADEFFXXX": ["IBAN"],
        "4111 1111 1111 1111 2 items": ["card number"],
        "order 12 4111 1111 1111 1111": ["card number"],
        "Order 1700000000000 shipped": [],
    }
    assert masked("4111 1111 1111 1111 2 items", found["4111 1111 1111 1111 2 items"]) == "[card number] 2 items"


def test_a_single_label_counts_once_in_the_balance_finding() -> None:
    found = by_check(run_checks([(f"row {index}", "only") for index in range(5)], None, CheckLimits()))["balance"]
    assert (found.status, found.count) == ("warning", 1)


def test_label_counts_of_the_whole_result_replace_the_sample_for_balance() -> None:
    sample = [(f"row {index}", "common") for index in range(150)]
    counted = {"common": 9_000, "rare": 3}
    found = by_check(run_checks(sample, None, CheckLimits(), label_counts=counted))
    assert found["single_label"].status == "ok"
    balance = found["balance"]
    assert (balance.count, balance.rows, balance.table) == (2, 3, (("common", "9,000"), ("rare", "3")))
