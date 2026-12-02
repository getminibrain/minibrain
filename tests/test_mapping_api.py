from typing import Any

from tests.conftest import Harness

LABELS = ("billing", "bug", "account", "feature")


def tickets(rows: int = 120) -> bytes:
    lines = ["subject,body,category,tier,lang,split"]
    for index in range(rows):
        label = LABELS[index % 4]
        held = "test" if index % 4 == 0 else "train"
        lang = "de" if index % 10 == 9 else "en"
        tier = "gold" if index % 3 == 0 else "basic"
        lines.append(f"Issue {index},<p>Ticket {index:04d} is about {label} and more</p>,{label},{tier},{lang},{held}")
    return ("\n".join(lines) + "\n").encode()


def turns(conversations: int = 30) -> bytes:
    lines = ["conversation_id,speaker,text,position"]
    for index in range(conversations):
        lines.append(f"c{index},customer,Where is order {index}?,1")
        lines.append(f"c{index},agent,Order {index} ships today.,2")
    return ("\n".join(lines) + "\n").encode()


def upload(harness: Harness, data: bytes, name: str = "tickets.csv") -> dict[str, Any]:
    response = harness.client.post("/api/sources", files={"file": (name, data, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def post(harness: Harness, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = harness.client.post(f"/api/data/mappings/{path}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


MAPPING = {
    "inputs": ["subject", "body"],
    "context": ["tier"],
    "answers": ["category"],
    "filters": [{"column": "lang", "op": "is", "value": "en"}],
    "hold_out": [{"column": "split", "op": "is", "value": "test"}],
    "skip_empty": True,
}


def test_a_source_gets_a_proposal_for_each_preset(harness: Harness) -> None:
    source = upload(harness, tickets())
    found = post(harness, "proposal", {"source_ids": [source["id"]]})
    assert found["preset"] == "classify"
    assert found["mapping"]["inputs"] == ["subject", "body"] and found["mapping"]["answers"] == ["category"]
    assert found["mapping"]["hold_out"] == [{"column": "split", "op": "is", "value": "test"}]
    assert [item["role"] for item in found["reasons"]] == ["input", "answer", "hold_out"]
    general = post(harness, "proposal", {"source_ids": [source["id"]], "preset": "general"})
    assert general["preset"] == "general" and general["mapping"]["answers"] == ["category"]
    refused = post(harness, "proposal", {"source_ids": [source["id"]], "preset": "sql"})
    assert refused["mapping"] is None and "SQL" in refused["note"]
    unknown = harness.client.post("/api/data/mappings/proposal", json={"source_ids": [source["id"]], "preset": "x"})
    assert unknown.status_code == 400 and "no preset called x" in unknown.json()["detail"]


def test_picked_columns_compile_to_sql_that_reads_back(harness: Harness) -> None:
    source = upload(harness, tickets())
    written = post(harness, "sql", {"source_ids": [source["id"]], "mapping": MAPPING})
    assert "concat_ws(chr(10)" in written["sql"] and "THEN 'eval' END AS split" in written["sql"]
    assert "\"lang\" = 'en'" in written["sql"] and '"lang"' in written["preview_sql"].split("FROM")[0]
    back = post(harness, "parse", {"sql": written["sql"]})
    assert back["reason"] is None and back["source_ids"] == [source["id"]]
    assert back["mapping"] == MAPPING | {"messages": None, "turns": None}
    ran = harness.client.post("/api/query", json={"sql": written["preview_sql"]})
    assert ran.status_code == 200, ran.text
    assert ran.json()["columns"] == ["input", "label", "split", "lang"]
    missing = harness.client.post(
        "/api/data/mappings/sql", json={"source_ids": [source["id"]], "mapping": MAPPING | {"answers": ["nope"]}}
    )
    assert missing.status_code == 422 and "no column called nope" in missing.json()["detail"]


def test_sql_that_columns_cannot_show_says_why(harness: Harness) -> None:
    upload(harness, tickets())
    joined = post(
        harness,
        "parse",
        {"sql": "SELECT a.body AS input, b.category AS label FROM tickets a JOIN tickets b USING (body)"},
    )
    assert joined["mapping"] is None and joined["reason"] == "it joins tables"
    unknown = post(harness, "parse", {"sql": "SELECT body AS input, category AS label FROM nowhere"})
    assert unknown["mapping"] is None and "no source" in unknown["reason"]


def test_a_dataset_saved_from_picked_columns_holds_out_the_rows_asked_for(harness: Harness) -> None:
    source = upload(harness, tickets())
    body = {"name": "Tickets", "source_id": source["id"], "mapping": MAPPING, "cleanup": {"rare": 2}}
    created = harness.client.post("/api/datasets", json=body)
    assert created.status_code == 201, created.text
    dataset = created.json()
    assert dataset["mode"] == "columns"
    assert dataset["mapping"]["columns"] == MAPPING | {"messages": None, "turns": None}
    assert dataset["mapping"]["cleanup"]["rare"] == 2
    version = dataset["dataset_version"]
    assert version["rows"] == 108
    assert version["counts"]["eval"] == 11 + 30
    rows = harness.client.get(f"/api/dataset-versions/{version['id']}/rows?rows=5").json()["rows"]
    assert all(
        row["input"].endswith(("\n\nSources:\n\n[1] tier\ngold", "\n\nSources:\n\n[1] tier\nbasic")) for row in rows
    )
    back = post(harness, "parse", {"sql": dataset["mapping"]["sql"], "dataset": dataset["slug"]})
    assert back["cleanup"]["rare"] == 2 and back["mapping"]["hold_out"] == MAPPING["hold_out"]


def test_held_out_rows_stay_held_out_through_the_steps(harness: Harness) -> None:
    source = upload(harness, tickets())
    body = {"name": "Stepped", "source_id": source["id"], "mapping": MAPPING, "steps": [{"step": "strip_html"}]}
    created = harness.client.post("/api/datasets", json=body)
    assert created.status_code == 201, created.text
    version = created.json()["dataset_version"]
    assert version["counts"]["eval"] == 11 + 30
    assert version["steps"][0]["changed"] == 108


def test_one_row_per_turn_becomes_conversations(harness: Harness) -> None:
    source = upload(harness, turns(), "chats.csv")
    found = post(harness, "proposal", {"source_ids": [source["id"]]})
    assert found["preset"] == "general"
    assert found["mapping"]["turns"] == {
        "conversation": "conversation_id",
        "role": "speaker",
        "content": "text",
        "order": "position",
        "user": "customer",
        "assistant": "agent",
    }
    created = harness.client.post(
        "/api/datasets", json={"name": "Chats", "source_id": source["id"], "mapping": found["mapping"]}
    )
    assert created.status_code == 201, created.text
    version = created.json()["dataset_version"]
    assert version["rows"] == 30
    rows = harness.client.get(f"/api/dataset-versions/{version['id']}/rows?rows=1").json()["rows"]
    assert rows[0]["input"].startswith("Where is order") and rows[0]["label"].startswith("Order")


def test_a_source_added_without_columns_gets_the_confident_proposal(harness: Harness) -> None:
    source = upload(harness, tickets())
    created = harness.client.post("/api/datasets", json={"name": "Auto", "source_id": source["id"]}).json()
    assert created["mapping"]["columns"]["answers"] == ["category"]
    assert created["mapping"]["columns"]["hold_out"] == MAPPING["hold_out"]
    assert created["dataset_version"]["counts"]["eval"] > 30
