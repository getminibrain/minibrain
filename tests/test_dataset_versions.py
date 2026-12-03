from pathlib import Path

import pytest
from sqlalchemy import select

from minibrain.data import splits
from minibrain.registry.files import store_for
from minibrain.registry.models import Artifact, DatasetVersion
from tests.conftest import ADMIN_EMAIL, Harness, blank_dataset, tickets_csv
from tests.test_flow import SLUG, create_with_dataset, finish

pytestmark = pytest.mark.both_stores


def upload(harness: Harness, rows: int = 200, name: str = "tickets.csv") -> dict:
    response = harness.client.post("/api/sources", files={"file": (name, tickets_csv(rows), "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def dataset_with_model(harness: Harness, rows: int = 200) -> dict:
    source = upload(harness, rows)
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source["id"]})
    harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Support Triage",
        },
    )
    harness.client.put(f"/api/models/{SLUG}/dataset", json={"dataset": "tickets"})
    return source


def save(harness: Harness, slug: str = "tickets") -> dict:
    response = harness.client.post(f"/api/datasets/{slug}/versions")
    assert response.status_code == 201, response.text
    return response.json()


def versions(harness: Harness, slug: str = "tickets") -> list[dict]:
    return harness.client.get(f"/api/datasets/{slug}/versions").json()


def remap(harness: Harness, where: str, slug: str = "tickets") -> dict:
    sql = f"SELECT text AS input, category AS label FROM tickets WHERE {where}"
    response = harness.client.put(f"/api/datasets/{slug}/mapping", json={"sql": sql})
    assert response.status_code == 200, response.text
    return response.json()["dataset_version"]


def test_creating_a_dataset_saves_version_1_as_a_content_hashed_parquet_copy(harness: Harness) -> None:
    dataset_with_model(harness)
    [first] = versions(harness)
    assert (first["number"], first["rows"], first["saved"], first["dataset"], first["versions"]) == (
        1,
        200,
        True,
        "tickets",
        [],
    )
    assert first["counts"] == {"golden": 20, "eval": 30, "shots": 4, "train": 146}
    store = store_for(harness.settings)
    assert store.has(first["hash"])
    with store.open(first["hash"]) as stream:
        assert stream.read(4) == b"PAR1"
    again = save(harness)
    assert (again["id"], again["hash"], again["number"]) == (first["id"], first["hash"], 1)
    filtered = remap(harness, "category <> 'bug'")
    assert (filtered["number"], filtered["rows"]) == (2, 150) and filtered["hash"] != first["hash"]
    assert [item["number"] for item in versions(harness)] == [2, 1]
    summary = harness.client.get("/api/datasets/tickets").json()
    assert summary["dataset_version"]["id"] == filtered["id"]
    assert summary["changed"] == {"data": False, "query": False, "dataset": False}
    back = remap(harness, "category IS NOT NULL")
    assert (back["number"], back["hash"]) == (3, first["hash"])


def test_a_dataset_with_no_columns_picked_has_no_version_until_it_is_mapped(harness: Harness) -> None:
    rows = "\n".join(["question,team", *(f"ticket {n},note {n} on the order" for n in range(120))]).encode()
    response = harness.client.post("/api/sources", files={"file": ("plain.csv", rows, "text/csv")})
    assert response.status_code == 201, response.text
    created = harness.client.post("/api/datasets", json={"name": "Plain", "source_id": response.json()["id"]})
    assert created.status_code == 201, created.text
    assert (created.json()["mapping"]["sql"], created.json()["dataset_version"]) == (None, None)
    assert versions(harness, "plain") == []
    mapped = harness.client.put(
        "/api/datasets/plain/mapping",
        json={"source_id": response.json()["id"], "input_column": "question", "label_column": "team"},
    )
    assert mapped.status_code == 200, mapped.text
    assert [item["number"] for item in versions(harness, "plain")] == [1]
    stacked = harness.client.post(
        "/api/datasets", json={"name": "Stacked", "sql": "SELECT question AS input, team AS label FROM plain"}
    )
    assert stacked.status_code == 201, stacked.text
    assert stacked.json()["dataset_version"]["number"] == 1


def test_training_uses_the_chosen_dataset_version(harness: Harness) -> None:
    source = dataset_with_model(harness)
    [first] = versions(harness)
    second = remap(harness, "category <> 'feature'")
    assert harness.client.get(f"/api/models/{SLUG}").json()["dataset_version"]["id"] == second["id"]
    chosen = {"kind": "lora", "max_rows": 100, "dataset_version_id": first["id"]}
    version = harness.client.post(f"/api/models/{SLUG}/versions", json=chosen)
    assert version.status_code == 201, version.text
    found = version.json()
    assert (found["dataset_version_id"], found["dataset_version_number"], found["dataset_slug"]) == (
        first["id"],
        1,
        "tickets",
    )
    claim = harness.claim(["train"])
    assert claim is not None
    assert claim["params"]["dataset_version"]["packing"] == "file"
    assert claim["params"]["dataset_version"]["name"] == "dataset_version.parquet"
    assert claim["params"]["dataset_version"]["id"] == first["hash"]
    scored = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).json()
    assert (scored["dataset_version_id"], scored["dataset_version_number"], scored["dataset_version_rows"]) == (
        second["id"],
        2,
        150,
    )
    assert [item["number"] for item in versions(harness)] == [2, 1]
    other = harness.client.post("/api/datasets", json={"name": "Other", "source_id": source["id"]})
    assert other.status_code == 201, other.text
    for wrong in (999, other.json()["dataset_version"]["id"]):
        refused = harness.client.post(
            f"/api/models/{SLUG}/versions", json={"kind": "prompt", "dataset_version_id": wrong}
        )
        assert refused.status_code == 409 and "pick a version" in refused.json()["detail"]


def test_a_source_change_offers_an_update_that_makes_the_next_version(harness: Harness, tmp_path: Path) -> None:
    root = tmp_path / "exports"
    root.mkdir()
    (root / "jan.csv").write_bytes(tickets_csv(150))
    harness.client.put("/api/policies/data_folders", json={"value": [str(root)]})
    source = harness.client.post("/api/sources/folders", json={"path": str(root), "name": "Exports"}).json()
    created = harness.client.post("/api/datasets", json={"name": "Exports", "source_id": source["id"]}).json()
    assert (created["dataset_version"]["number"], created["dataset_version"]["rows"]) == (1, 150)
    assert created["changed"] == {"data": False, "query": False, "dataset": False}
    (root / "feb.csv").write_bytes(tickets_csv(60))
    summary = harness.client.get("/api/datasets/exports").json()
    assert summary["changed"] == {"data": True, "query": False, "dataset": False}
    assert summary["splits"] is None and summary["dataset_version"]["number"] == 1
    updated = save(harness, "exports")
    assert (updated["number"], updated["rows"]) == (2, 210)
    after = harness.client.get("/api/datasets/exports").json()
    assert after["changed"]["data"] is False and after["dataset_version"]["number"] == 2


def test_splits_are_derived_from_the_parquet_file(harness: Harness) -> None:
    dataset_with_model(harness)
    taken = save(harness)
    path = store_for(harness.settings).materialize(taken["hash"], "file", "dataset_version.parquet")
    assert [len(splits.read_split(path, name)) for name in splits.SPLITS] == [20, 30, 4, 146]
    found = splits.parquet_splits(str(path))
    assert splits.answer_labels([example for examples in found.values() for example in examples]) == [
        "account",
        "billing",
        "bug",
        "feature",
    ]
    assert {shot.expected for shot in found["shots"]} == {"account", "billing", "bug", "feature"}


def test_the_row_limit_refuses_large_versions_with_a_way_out(harness: Harness) -> None:
    source = dataset_with_model(harness)
    current = harness.client.get("/api/settings/data").json()
    assert (current["row_limit"], current["keep_versions"]) == (200_000, 5)
    changed = harness.client.put("/api/settings/data", json={"row_limit": 150}).json()
    assert (changed["row_limit"], changed["keep_versions"]) == (150, 5)
    assert harness.client.get("/api/datasets/tickets").json()["row_limit"] == 150
    refused = harness.client.post("/api/datasets/tickets/versions")
    assert refused.status_code == 409
    assert "the limit is 150" in refused.json()["detail"] and refused.json()["total_rows"] == 200
    created = harness.client.post("/api/datasets", json={"name": "Too big", "source_id": source["id"]})
    assert created.status_code == 409 and "the limit is 150" in created.json()["detail"]
    assert harness.client.get("/api/datasets/too-big").status_code == 404
    remapped = harness.client.put(
        "/api/datasets/tickets/mapping",
        json={"sql": "SELECT text AS input, category AS label FROM tickets WHERE text <> ''"},
    )
    assert remapped.status_code == 409
    assert harness.client.get("/api/datasets/tickets").json()["mapping"]["input_column"] == "text"
    assert harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).status_code == 201
    assert harness.client.put("/api/settings/data", json={"row_limit": 5}).status_code == 422


def test_too_few_rows_block_training_but_not_saving(harness: Harness) -> None:
    dataset_with_model(harness, rows=6)
    latest = versions(harness)[0]
    assert latest["counts"] == {}
    reason = "The data has 6 rows after removing empty and repeated inputs; training and scoring need at least 10."
    assert latest["too_few_rows"] == reason
    check = next(item for item in latest["checks"] if item["check"] == "empty")
    assert (check["status"], check["title"], check["count"]) == ("blocked", "Too few rows to train on", 6)
    assert "6 rows are left" in check["detail"] and "at least 10" in check["detail"]
    refused = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"})
    assert refused.status_code == 409 and refused.json()["detail"] == reason
    assert save(harness)["too_few_rows"] == reason


def test_a_few_dozen_rows_train_with_a_warning(harness: Harness) -> None:
    dataset_with_model(harness, rows=40)
    latest = versions(harness)[0]
    assert latest["too_few_rows"] is None
    check = next(item for item in latest["checks"] if item["check"] == "empty")
    assert (check["status"], check["title"], check["count"]) == ("warning", "Few rows to train on", 40)
    assert harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).status_code == 201


def stored_dataset_versions(harness: Harness) -> list[DatasetVersion]:
    with harness.sessions() as session:
        return list(session.scalars(select(DatasetVersion).order_by(DatasetVersion.id)))


def numbers(harness: Harness) -> list[int | None]:
    return [dataset_version.number for dataset_version in stored_dataset_versions(harness)]


def test_retention_keeps_used_versions_the_latest_and_the_last_unused_ones(harness: Harness) -> None:
    dataset_with_model(harness)
    harness.client.put("/api/settings/data", json={"keep_versions": 2})
    for category in ("bug", "feature", "account"):
        remap(harness, f"category <> '{category}'")
    assert numbers(harness) == [3, 4]
    third = versions(harness)[1]
    trained = harness.client.post(
        f"/api/models/{SLUG}/versions", json={"kind": "prompt", "dataset_version_id": third["id"]}
    ).json()
    assert trained["dataset_version_id"] == third["id"]
    finish(harness, "eval")
    remap(harness, "text <> ''")
    remap(harness, "category <> 'billing'")
    assert numbers(harness) == [3, 5, 6]
    assert harness.client.put("/api/settings/data", json={"keep_versions": 0}).status_code == 200
    assert numbers(harness) == [3, 6]
    assert harness.client.delete(f"/api/models/{SLUG}/versions/1").status_code == 204
    assert numbers(harness) == [6]


def test_feedback_copies_are_removed_with_their_versions(harness: Harness) -> None:
    dataset_with_model(harness)
    [first] = versions(harness)
    played = harness.client.post(
        f"/api/models/{SLUG}/feedback",
        json={"rating": "down", "input": "ticket 0 about billing", "output": "billing", "correction": "bug"},
    ).json()
    assert harness.client.post(f"/api/feedback/{played['id']}/review", json={"decision": "accept"}).status_code == 200
    version = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).json()
    copy = next(item for item in stored_dataset_versions(harness) if item.id == version["dataset_version_id"])
    assert (copy.number, copy.base_id, copy.feedback_rows, copy.saved) == (None, first["id"], 1, False)
    assert version["dataset_version_number"] == 1
    assert versions(harness)[0]["versions"] == [f"{SLUG}@1"]
    finish(harness, "eval")
    assert harness.client.delete(f"/api/models/{SLUG}/versions/1").status_code == 204
    assert [item.id for item in stored_dataset_versions(harness)] == [first["id"]]
    assert not store_for(harness.settings).has(copy.hash)
    with harness.sessions() as session:
        assert session.get(Artifact, copy.hash) is None
    usage = {group["kind"]: group for group in harness.client.get("/api/system/infrastructure").json()["usage"]}
    assert [item["count"] for item in usage["datasets"]["items"]] == [1]


def test_two_dataset_versions_diff_by_input_with_label_shift(harness: Harness) -> None:
    dataset_with_model(harness)
    before = save(harness)
    harness.client.put(
        "/api/datasets/tickets/mapping",
        json={
            "sql": "SELECT text AS input, CASE WHEN text = 'ticket 0 about billing' THEN 'bug' "
            "ELSE category END AS label FROM tickets WHERE category <> 'feature' "
            "UNION ALL SELECT 'a brand new ticket', 'billing'"
        },
    )
    after = save(harness)
    diff = harness.client.get(f"/api/dataset-versions/{before['id']}/diff/{after['id']}")
    assert diff.status_code == 200, diff.text
    found = diff.json()
    assert (found["before"]["id"], found["after"]["id"]) == (before["id"], after["id"])
    assert (found["added"], found["removed"], found["relabelled"], found["unchanged"]) == (1, 50, 1, 149)
    shifts = {item["label"]: (item["before"], item["after"]) for item in found["labels"]}
    assert shifts == {"billing": (50, 50), "bug": (50, 51), "account": (50, 50), "feature": (50, 0)}
    assert found["after"]["rows"] == 151
    assert (found["before"]["taken_by"], found["after"]["taken_by"]) == (ADMIN_EMAIL, ADMIN_EMAIL)
    assert harness.client.get("/api/dataset-versions/999/diff/1").status_code == 404


def changed(harness: Harness, before: dict, after: dict, **query: str | int | list[str]) -> dict:
    response = harness.client.get(f"/api/dataset-versions/{before['id']}/diff/{after['id']}/rows", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_rows_that_changed_page_on_the_server_by_kind_and_search(harness: Harness) -> None:
    dataset_with_model(harness)
    before = save(harness)
    harness.client.put(
        "/api/datasets/tickets/mapping",
        json={
            "sql": "SELECT text AS input, CASE WHEN text = 'ticket 0 about billing' THEN 'bug' "
            "ELSE category END AS label FROM tickets WHERE category <> 'feature' "
            "UNION ALL SELECT 'a brand new ticket', 'billing'"
        },
    )
    after = save(harness)
    first = changed(harness, before, after, rows=3)
    assert (first["total"], first["offset"]) == (52, 0)
    assert first["counts"] == {"added": 1, "removed": 50, "relabelled": 1}
    assert first["rows"][0] == {"change": "added", "input": "a brand new ticket", "before": None, "after": "billing"}
    assert [row["change"] for row in first["rows"]] == ["added", "removed", "removed"]
    assert first["rows"][1]["after"] is None
    last = changed(harness, before, after, offset=50, rows=10)
    assert last["rows"][-1] == {
        "change": "relabelled",
        "input": "ticket 0 about billing",
        "before": "billing",
        "after": "bug",
    }
    assert len(last["rows"]) == 2
    relabelled = changed(harness, before, after, change="relabelled")
    assert (relabelled["total"], len(relabelled["rows"])) == (1, 1)
    both = changed(harness, before, after, change=["added", "relabelled"])
    assert [row["change"] for row in both["rows"]] == ["added", "relabelled"]
    searched = changed(harness, before, after, search="  About ACCOUNT ")
    assert searched["counts"] == {"added": 0, "removed": 0, "relabelled": 0}
    by_label = changed(harness, before, after, search="BUG")
    assert by_label["counts"] == {"added": 0, "removed": 0, "relabelled": 1}
    one = changed(harness, before, after, search="ticket 199")
    assert [(row["change"], row["input"]) for row in one["rows"]] == [("removed", "ticket 199 about feature")]
    assert changed(harness, before, after, search="%")["total"] == 0
    assert (
        harness.client.get(f"/api/dataset-versions/{before['id']}/diff/{after['id']}/rows?change=moved").status_code
        == 422
    )
    assert harness.client.get(f"/api/dataset-versions/999/diff/{after['id']}/rows").status_code == 404


def test_the_models_list_shows_the_dataset_and_a_newer_version(harness: Harness) -> None:
    dataset_with_model(harness)
    first = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"})
    assert first.status_code == 201, first.text
    remap(harness, "category <> 'feature'")
    row = next(item for item in harness.client.get("/api/models").json() if item["key"] == SLUG)
    assert row["dataset"] == {"key": "tickets", "name": "Tickets", "demo": False, "version": 1, "latest": 2}
    assert row["versions"][0]["dataset_version"] == 1


def test_a_dataset_version_pages_its_saved_rows_with_their_types(harness: Harness) -> None:
    dataset_with_model(harness)
    first = save(harness)
    remap(harness, "category <> 'bug'")
    page = harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"rows": 30})
    assert page.status_code == 200, page.text
    found = page.json()
    assert (found["total"], found["offset"], len(found["rows"])) == (200, 0, 30)
    assert found["columns"] == [{"name": "input", "type": "VARCHAR"}, {"name": "label", "type": "VARCHAR"}]
    assert set(found["rows"][0]) == {"input", "label"}
    assert [message["role"] for message in found["example"]] == ["user", "assistant"]
    rest = harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"rows": 500, "offset": 190}).json()
    assert (rest["offset"], len(rest["rows"])) == (190, 10)
    whole = harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"rows": 200}).json()["rows"]
    assert (
        whole[30:40]
        == harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"rows": 10, "offset": 30}).json()[
            "rows"
        ]
    )
    assert {row["label"] for row in whole} == {"billing", "bug", "account", "feature"}


def test_dataset_version_rows_refuse_unknown_versions_and_oversized_pages(harness: Harness) -> None:
    dataset_with_model(harness)
    first = save(harness)
    assert harness.client.get("/api/dataset-versions/999/rows").status_code == 404
    assert harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"rows": 501}).status_code == 422
    assert harness.client.get(f"/api/dataset-versions/{first['id']}/rows", params={"offset": -1}).status_code == 422


def test_a_dataset_version_keeps_the_query_and_sources_it_was_saved_with(harness: Harness) -> None:
    dataset_with_model(harness)
    first = save(harness)
    remap(harness, "category <> 'bug'")
    older = next(item for item in versions(harness) if item["id"] == first["id"])
    assert (older["sql"], older["sources"]) == (first["sql"], 1)
    assert "category <> 'bug'" not in (older["sql"] or "")
    assert "category <> 'bug'" in (versions(harness)[0]["sql"] or "")


def test_answers_say_plainly_when_a_dataset_versions_rows_are_missing(harness: Harness) -> None:
    dataset_version = create_with_dataset(harness)
    version = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).json()
    with harness.sessions() as session:
        found = session.get(DatasetVersion, dataset_version["id"])
        assert found is not None and found.artifact_id is not None
        harness.app.state.store.delete(found.artifact_id)
    answers = harness.client.get(f"/api/models/{SLUG}/versions/{version['number']}/answers")
    assert answers.status_code == 409, answers.text
    assert "missing from storage" in answers.json()["detail"]
