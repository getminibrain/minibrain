from typing import Any

import pytest

from minibrain.data.mapping import ColumnMap, Condition
from minibrain.data.schema_changes import compared, swapped_map, swapped_sql, trailing_name, usage_of
from minibrain.registry.models import DatasetVersion
from tests.conftest import Harness, listed_dataset

TOPICS = ("billing", "bug", "feature", "account")


def table(header: str, rows: list[str]) -> bytes:
    return ("\n".join([header, *rows]) + "\n").encode()


def tickets(rows: int = 120, text: str = "text", label: str = "category") -> bytes:
    return table(f"{text},{label}", [f"ticket {n} about {TOPICS[n % 4]},{TOPICS[n % 4]}" for n in range(rows)])


def upload(harness: Harness, data: bytes, replace: bool = False) -> dict[str, Any]:
    params = {"name_taken": "replace"} if replace else {}
    response = harness.client.post("/api/sources", params=params, files={"file": ("tickets.csv", data, "text/csv")})
    assert response.status_code in (200, 201), response.text
    return response.json()


def picked(harness: Harness) -> dict[str, Any]:
    source = upload(harness, tickets())
    body = {
        "name": "Tickets",
        "source_id": source["id"],
        "mapping": {"inputs": ["text"], "answers": ["category"]},
    }
    response = harness.client.post("/api/datasets", json=body)
    assert response.status_code == 201, response.text
    assert response.json()["dataset_version"]["number"] == 1
    return response.json()


def written(harness: Harness) -> dict[str, Any]:
    upload(harness, tickets())
    body = {"name": "Tickets", "sql": "SELECT text AS input, category AS label FROM tickets WHERE text <> ''"}
    response = harness.client.post("/api/datasets", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def dataset(harness: Harness) -> dict[str, Any]:
    return listed_dataset(harness.client, "tickets")


def test_each_version_records_its_sources_columns_and_types(harness: Harness) -> None:
    picked(harness)
    [first] = harness.client.get("/api/datasets/tickets/versions").json()
    with harness.sessions() as session:
        found = session.get(DatasetVersion, first["id"])
        assert found is not None
        assert found.source_columns == {"tickets": [["text", "VARCHAR"], ["category", "VARCHAR"]]}
    assert dataset(harness)["schema_change"] is None


def test_a_removed_mapped_column_refuses_to_save_and_names_the_column(harness: Harness) -> None:
    picked(harness)
    upload(harness, table("id,category", [f"{n},{TOPICS[n % 4]}" for n in range(120)]), replace=True)
    note = dataset(harness)["schema_change"]
    assert note["blocking"] is True and note["tone"] == "destructive"
    assert note["title"] == "The source changed since v1"
    assert note["swaps"] == []
    assert "text is gone and id is new." in note["message"]
    assert "The input reads text: pick another column for it, or put text back in tickets." in note["message"]
    assert {(item["column"], item["change"], item["used"]) for item in note["columns"]} == {
        ("text", "removed", True),
        ("id", "added", False),
    }
    refused = harness.client.post("/api/datasets/tickets/versions")
    assert refused.status_code == 409, refused.text
    detail = refused.json()["detail"]
    assert detail.startswith("The source changed since v1: text is gone and id is new.")
    assert "put text back in tickets" in detail
    assert "Referenced column" not in detail and "Binder Error" not in detail
    assert [item["number"] for item in harness.client.get("/api/datasets/tickets/versions").json()] == [1]
    preview = harness.client.get("/api/datasets/tickets/preview")
    assert preview.status_code == 422
    assert preview.json()["detail"] == detail


def test_a_renamed_column_offers_its_replacement_and_one_click_swaps_it(harness: Harness) -> None:
    picked(harness)
    upload(harness, tickets(text="body"), replace=True)
    note = dataset(harness)["schema_change"]
    assert note["message"].startswith("text is gone and body is new. Use body as the input?")
    [swap] = note["swaps"]
    assert (swap["column"], swap["replacement"], swap["role"], swap["question"]) == (
        "text",
        "body",
        "input",
        "Use body as the input?",
    )
    refused = harness.client.post("/api/datasets/tickets/versions")
    assert refused.status_code == 409
    assert "Use body as the input, or put text back in tickets." in refused.json()["detail"]
    swapped = harness.client.post("/api/datasets/tickets/schema/swap", json={"column": "text", "replacement": "body"})
    assert swapped.status_code == 200, swapped.text
    after = swapped.json()
    assert after["mapping"]["columns"]["inputs"] == ["body"]
    assert after["dataset_version"]["number"] == 1
    assert after["schema_change"] is None


def test_the_editor_check_swaps_the_column_in_written_sql(harness: Harness) -> None:
    written(harness)
    upload(harness, tickets(text="message"), replace=True)
    sql = "SELECT text AS input, category AS label FROM tickets WHERE text <> ''"
    checked = harness.client.post("/api/datasets/tickets/schema", json={"sql": sql})
    assert checked.status_code == 200, checked.text
    [swap] = checked.json()["swaps"]
    assert swap["question"] == "Use message as the input?"
    assert swap["sql"] == "SELECT message AS input, category AS label FROM tickets WHERE message <> ''"
    saved = harness.client.put("/api/datasets/tickets/mapping", json={"sql": sql})
    assert saved.status_code == 409
    assert "message" in saved.json()["detail"] and "Binder Error" not in saved.json()["detail"]
    fixed = harness.client.put("/api/datasets/tickets/mapping", json={"sql": swap["sql"]})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["schema_change"] is None


def test_picked_columns_are_checked_before_they_compile(harness: Harness) -> None:
    source = picked(harness)["sources"][0]
    upload(harness, tickets(text="content"), replace=True)
    body = {"source_ids": [source["id"]], "mapping": {"inputs": ["text"], "answers": ["category"]}}
    checked = harness.client.post("/api/datasets/tickets/schema", json=body).json()
    assert checked["swaps"][0]["replacement"] == "content" and checked["swaps"][0]["sql"] is None
    refused = harness.client.put("/api/datasets/tickets/mapping", json={"source_id": source["id"], **body})
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith("The source changed since v1: text is gone and content is new.")


def test_a_mapped_column_that_changes_type_warns_and_still_saves(harness: Harness) -> None:
    picked(harness)
    numbered = table("text,category", [f"ticket {n} about {TOPICS[n % 4]},{n % 4}" for n in range(120)])
    upload(harness, numbered, replace=True)
    note = dataset(harness)["schema_change"]
    assert note["tone"] == "warning" and note["blocking"] is False
    assert note["message"] == "category was text, now whole numbers: labels may not match earlier versions."
    saved = harness.client.post("/api/datasets/tickets/versions")
    assert saved.status_code == 201, saved.text
    assert dataset(harness)["schema_change"] is None


def test_a_new_column_is_only_listed(harness: Harness) -> None:
    picked(harness)
    wider = table("text,category,notes", [f"ticket {n},{TOPICS[n % 4]},note {n}" for n in range(120)])
    upload(harness, wider, replace=True)
    note = dataset(harness)["schema_change"]
    assert (note["tone"], note["blocking"], note["message"]) == ("info", False, "notes is new.")


def test_the_compare_page_lists_the_column_changes(harness: Harness) -> None:
    picked(harness)
    changed = table("text,category,notes", [f"ticket {n},{n % 4},note {n}" for n in range(120)])
    upload(harness, changed, replace=True)
    second = harness.client.post("/api/datasets/tickets/versions")
    assert second.status_code == 201, second.text
    versions = {item["number"]: item["id"] for item in harness.client.get("/api/datasets/tickets/versions").json()}
    diff = harness.client.get(f"/api/dataset-versions/{versions[1]}/diff/{versions[2]}").json()
    assert {(item["column"], item["change"], item["before"], item["after"]) for item in diff["columns"]} == {
        ("category", "retyped", "VARCHAR", "BIGINT"),
        ("notes", "added", None, "VARCHAR"),
    }


def test_duckdb_binder_errors_name_the_column(harness: Harness) -> None:
    upload(harness, tickets())
    response = harness.client.post("/api/query", json={"sql": "SELECT body AS input, category AS label FROM tickets"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail.startswith("no table the query reads has a column called body")
    assert "Binder Error" not in detail and "Referenced column" not in detail
    qualified = harness.client.post("/api/query", json={"sql": "SELECT t.body AS input FROM tickets t"})
    assert qualified.json()["detail"].startswith("t has no column called body")


def test_values_pick_the_replacement_among_several_new_columns() -> None:
    before = {"t": [["review", "VARCHAR"], ["category", "VARCHAR"]]}
    after = {"t": [["alpha", "VARCHAR"], ["beta", "VARCHAR"], ["category", "VARCHAR"]]}
    usage = usage_of("SELECT review AS input, category AS label FROM t", None)
    found = compared(4, before, after, usage, values=lambda gone, new: 0.9 if new.column == "beta" else 0.1)
    assert found is not None
    assert [(swap.column, swap.replacement) for swap in found.swaps] == [("review", "beta")]
    assert found.message.startswith("review is gone and alpha and beta are new. Use beta as the input?")
    unsure = compared(4, before, after, usage, values=lambda gone, new: 0.1)
    assert unsure is not None and unsure.swaps == ()


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ('SELECT "body" AS input FROM t', "SELECT text AS input FROM t"),
        ("SELECT t.body AS input, 'body' AS x FROM t", "SELECT t.text AS input, 'body' AS x FROM t"),
        ("SELECT upper(Body) AS input FROM t -- body", "SELECT upper(text) AS input FROM t -- body"),
    ],
)
def test_swapped_sql_changes_only_column_references(sql: str, expected: str) -> None:
    assert swapped_sql(sql, "body", "text") == expected


@pytest.mark.timeout(5)
def test_the_name_at_the_end_of_a_reference_is_found_in_one_pass() -> None:
    assert trailing_name(b't."a""b"') == (2, '"a""b"')
    assert trailing_name(b"t.Body_2") == (2, "Body_2")
    assert trailing_name(b"t.2x") == (3, "x")
    assert trailing_name(b"A" * 200_000 + b"!") is None
    assert trailing_name(b"$" * 200_000) is None
    assert trailing_name(b'"' + b'""' * 100_000 + b"!") is None


def test_swapped_map_reaches_every_place_a_column_is_named() -> None:
    mapping = ColumnMap(
        user="Subject: {body}", assistant="{label}", filters=(Condition("body", "filled"),), hold_out=()
    )
    found = swapped_map(mapping, "body", "text")
    assert (found.user, found.filters[0].column) == ("Subject: {text}", "text")
