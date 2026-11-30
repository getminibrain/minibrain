from tests.conftest import Harness, blank_dataset, tickets_csv

LABELS_CSV = b"label,team\nbilling,finance\nbug,engineering\naccount,support\nfeature,product\n"


def upload(harness: Harness, name: str, data: bytes) -> dict:
    response = harness.client.post("/api/sources", files={"file": (name, data, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def test_sources_get_stable_unique_table_names(harness: Harness) -> None:
    first = upload(harness, "Support tickets.csv", tickets_csv())
    second = upload(harness, "Support tickets.csv", tickets_csv(10))
    assert (first["table"], second["table"]) == ("support_tickets", "support_tickets_2")
    renamed = harness.client.patch(f"/api/sources/{first['id']}", json={"name": "Help desk"}).json()
    assert (renamed["name"], renamed["table"]) == ("Help desk", "support_tickets")


def test_a_sql_dataset_joins_several_sources_by_table_name(harness: Harness) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    teams = upload(harness, "teams.csv", LABELS_CSV)
    sql = (
        "SELECT t.text AS input, teams.team AS label, t.category AS old_label "
        "FROM tickets t JOIN teams ON teams.label = t.category WHERE teams.team <> 'product'"
    )
    created = harness.client.post("/api/datasets", json={"name": "Routing", "sql": sql})
    assert created.status_code == 201, created.text
    dataset = created.json()
    assert dataset["mode"] == "sql"
    assert dataset["source_id"] is None
    assert [source["table"] for source in dataset["sources"]] == ["teams", "tickets"]
    assert dataset["rows"] == 150
    assert [column["name"] for column in dataset["columns"]] == ["input", "label", "old_label"]
    preview = harness.client.get("/api/datasets/routing/preview").json()
    assert preview["labels"] == ["engineering", "finance", "support"]
    assert preview["quality"]["rows"] == 150
    for source in (tickets, teams):
        assert harness.client.get(f"/api/sources/{source['id']}").json()["datasets"] == ["routing"]
    blocked = harness.client.delete(f"/api/sources/{teams['id']}")
    assert blocked.status_code == 409 and "Routing" in blocked.json()["detail"]


def test_the_source_alias_is_refused_alike_by_run_and_save_once_a_query_reads_several_sources(
    harness: Harness,
) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    upload(harness, "teams.csv", LABELS_CSV)
    harness.client.post(
        "/api/datasets",
        json={"name": "Tickets", "source_id": tickets["id"], "input_column": "text", "label_column": "category"},
    )
    sql = "SELECT s.text AS input, teams.team AS label FROM source s JOIN teams ON teams.label = s.category"
    ran = harness.client.post("/api/datasets/tickets/query", json={"sql": sql})
    saved = harness.client.put("/api/datasets/tickets/mapping", json={"sql": sql})
    for response in (ran, saved):
        assert response.status_code == 422, response.text
        assert response.json()["detail"].endswith("use their table names: teams, tickets")
    alone = "SELECT text AS input, category AS label FROM source"
    assert harness.client.post("/api/datasets/tickets/query", json={"sql": alone}).status_code == 200
    assert harness.client.put("/api/datasets/tickets/mapping", json={"sql": alone}).status_code == 200


def test_column_mode_generates_the_select_over_the_picked_source(harness: Harness) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    other = upload(harness, "other tickets.csv", tickets_csv(40))
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": tickets["id"]})
    mapped = harness.client.put(
        "/api/datasets/tickets/mapping",
        json={"source_id": other["id"], "input_column": "text", "label_column": "category"},
    ).json()
    assert mapped["mode"] == "columns"
    assert mapped["source_id"] == other["id"]
    assert mapped["rows"] == 40
    assert mapped["mapping"]["sql"].endswith("FROM other_tickets")
    assert harness.client.get(f"/api/sources/{tickets['id']}").json()["datasets"] == []


def test_queries_must_be_one_select_over_known_sources(harness: Harness) -> None:
    upload(harness, "tickets.csv", tickets_csv())
    for sql, message in (
        ("SELECT 1 AS input, 2 AS label", "reads no source"),
        ("SELECT text AS input, category AS label FROM tickets; SELECT 1", "one SELECT"),
        ("COPY (SELECT * FROM tickets) TO '/tmp/out.csv'", "single SELECT"),
        ("SELECT text, category FROM tickets", "input column and a label column"),
    ):
        response = harness.client.post("/api/datasets", json={"name": "Broken", "sql": sql})
        assert response.status_code == 422, response.text
        assert message in response.json()["detail"]
    ran = harness.client.post("/api/query", json={"sql": "SELECT category, count(*) AS n FROM tickets GROUP BY 1"})
    assert ran.status_code == 200 and len(ran.json()["rows"]) == 4
    assert ran.json()["types"] == ["VARCHAR", "BIGINT"]


def test_a_dataset_suggests_the_output_its_answers_hold(harness: Harness) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": tickets["id"]})
    labelled = harness.client.get("/api/datasets/tickets/output")
    assert labelled.status_code == 200, labelled.text
    assert labelled.json()["contract"]["labels"] == ["account", "billing", "bug", "feature"]
    rows = "".join(
        f'{{"input": "invoice {index}", "output": "{{\\"total\\": {index}, \\"currency\\": \\"EUR\\"}}"}}\n'
        for index in range(120)
    )
    invoices = harness.client.post(
        "/api/sources", files={"file": ("invoices.jsonl", rows.encode(), "application/x-ndjson")}
    ).json()
    harness.client.post("/api/datasets", json={"name": "Invoices", "source_id": invoices["id"]})
    found = harness.client.get("/api/datasets/invoices/output").json()["contract"]
    assert found["kind"] == "json" and found["labels"] is None
    assert found["json_schema"]["properties"] == {"total": {"type": "integer"}, "currency": {"type": "string"}}
    blank = blank_dataset(harness.client)
    assert harness.client.get(f"/api/datasets/{blank}/output").json() == {
        "contract": {"kind": "text", "json_schema": None, "labels": None},
        "basis": "no answer column is picked in the dataset yet",
        "preset": "general",
    }
    unpicked = upload(harness, "notes.csv", b"foo,bar\nhello,world\n")
    created = harness.client.post("/api/datasets", json={"name": "Notes", "source_id": unpicked["id"]}).json()
    assert created["mapping"]["sql"] is None
    unmapped = harness.client.get(f"/api/datasets/{created['slug']}/output").json()
    assert unmapped["basis"] == "no answer column is picked in the dataset yet"


def test_the_upload_error_names_every_accepted_format(harness: Harness) -> None:
    refused = harness.client.post("/api/sources", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert refused.status_code == 422
    assert refused.json()["detail"] == "unsupported file type: use CSV, TSV, JSON, JSON Lines or Parquet"


def test_a_single_source_dataset_can_say_from_source(harness: Harness) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": tickets["id"]})
    mapped = harness.client.put(
        "/api/datasets/tickets/mapping", json={"sql": "SELECT text AS input, category AS label FROM source"}
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["rows"] == 200
    queried = harness.client.post("/api/datasets/tickets/query", json={"sql": "SELECT count(*) AS n FROM source"})
    assert queried.json()["rows"] == [["200"]]


def test_a_new_dataset_takes_its_description_and_tags_or_is_not_made(harness: Harness) -> None:
    tickets = upload(harness, "tickets.csv", tickets_csv())
    picked = {"source_id": tickets["id"], "input_column": "text", "label_column": "category"}
    refused = harness.client.post("/api/datasets", json={"name": "Tickets", **picked, "tags": ["team:"]})
    assert refused.status_code == 422, refused.text
    assert harness.client.get("/api/datasets/tickets").status_code == 404
    created = harness.client.post(
        "/api/datasets",
        json={"name": "Tickets", **picked, "description": "  Routing  ", "tags": ["Team: fraud", "urgent"]},
    )
    assert created.status_code == 201, created.text
    assert (created.json()["description"], created.json()["tags"]) == ("Routing", ["team:fraud", "urgent"])
