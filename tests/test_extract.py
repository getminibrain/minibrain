import json
from typing import Any

from minibrain.presets import PLANNED, preset
from minibrain.registry.models import JobKind
from minibrain.tasks.answer_checks import run_answer_checks
from minibrain.tasks.contracts import json_contract, label_set
from minibrain.tasks.examples import single
from minibrain.tasks.graders import JsonFieldMatch, build, grade
from tests.conftest import Harness, blank_dataset, fake_adapter
from tests.test_flow import TIMING, bearer
from tests.test_general import held_out, versions

SLUG = "invoices"
SCHEMA = {
    "type": "object",
    "properties": {
        "vendor": {"type": "string"},
        "total": {"type": "number"},
        "due": {"type": ["string", "null"]},
    },
    "required": ["vendor", "total"],
}


def invoice(index: int) -> dict[str, Any]:
    return {"vendor": f"Vendor {index % 7}", "total": 100 + index, "due": None if index % 3 else "2026-12-01"}


def invoices_jsonl(rows: int = 120) -> bytes:
    lines = [
        json.dumps({"text": f"Invoice {index} from Vendor {index % 7} for {100 + index} EUR", "fields": invoice(index)})
        for index in range(rows)
    ]
    return ("\n".join(lines) + "\n").encode()


def dataset_of(harness: Harness, name: str, data: bytes) -> str:
    source = harness.client.post("/api/sources", files={"file": (name, data, "application/octet-stream")})
    assert source.status_code == 201, source.text
    dataset = harness.client.post("/api/datasets", json={"name": name, "source_id": source.json()["id"]})
    assert dataset.status_code == 201, dataset.text
    return dataset.json()["slug"]


def create_extractor(harness: Harness, **extra: Any) -> dict[str, Any]:
    dataset = dataset_of(harness, "invoices.jsonl", invoices_jsonl())
    body = {"name": "Invoices", "preset": "extract", "dataset": dataset} | extra
    created = harness.client.post("/api/models", json=body)
    assert created.status_code == 201, created.text
    return created.json()


def answer_all(harness: Harness, change: dict[int, str] | None = None) -> dict[str, list[str]]:
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None, "no eval job queued"
    splits = held_out(harness, claim["job_id"])
    edits = change or {}
    answers = {
        name: [edits.get(index, row.expected) if name == "eval" else row.expected for index, row in enumerate(rows)]
        for name, rows in splits.items()
    }
    body = {"token": claim["token"], "result": {"metrics": TIMING, "answers": answers}, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return answers


def wrong_vendor(expected: str) -> str:
    return json.dumps(json.loads(expected) | {"vendor": "Someone else"})


def test_extract_is_a_preset_with_a_schema_in_both_prompts() -> None:
    extract = preset("extract")
    contract = json_contract(SCHEMA)
    assert (extract.label, extract.noun, extract.contract, extract.view) == ("Extract", "Extractor", "json", "extract")
    assert '"vendor"' in extract.instructions(contract)
    assert '"vendor"' in extract.instructions(contract, trained=True)
    assert extract.instructions(contract) != extract.instructions(contract, trained=True)
    assert [item["name"] for item in extract.default_graders(contract)] == ["json_field_match", "json_valid"]
    assert extract.fits(contract)
    assert not extract.fits(label_set(["a", "b"]))
    assert extract.checks == ("answers_match_schema", "fields_filled")
    assert "extract" not in {item.key for item in PLANNED}
    assert preset("custom").view_for(contract) == "extract"


def test_field_match_compares_every_schema_field_and_treats_missing_as_null() -> None:
    contract = json_contract(SCHEMA)
    grader = build({"name": "json_field_match"}, contract)
    assert isinstance(grader, JsonFieldMatch)
    assert grader.fields == ("vendor", "total", "due")
    example = single("Invoice", '{"vendor": "Acme", "total": 120}')
    assert grader.score('{"vendor": "Acme", "total": 120.0, "due": null}', example) == {"json_field_match": 1.0}
    assert grader.score('{"vendor": "Acme", "total": 120, "due": "2026-01-01"}', example)["json_field_match"] < 1
    assert grader.score("not json", single("Invoice", '{"due": null}')) == {"json_field_match": 0.0}
    assert grader.score('{"vendor": "Acme", "total": true}', single("x", '{"vendor": "Acme", "total": 1}')) == {
        "json_field_match": 2 / 3
    }
    graded = grade([grader], contract, [example, example], ['{"vendor": "Acme", "total": 120}', '{"vendor": "B"}'])
    report = graded["reports"]["json_field_match"]
    assert [item["field"] for item in report["fields"]] == ["vendor", "total", "due"]
    assert report["all_right"] == 0.5
    checks = grader.checks('{"vendor": "B", "total": 120}', example)
    assert [(check.field, check.expected, check.answer, check.right) for check in checks] == [
        ("vendor", "Acme", "B", False),
        ("total", 120, 120, True),
        ("due", None, None, True),
    ]


def test_answer_checks_find_rows_that_break_the_schema_and_empty_fields() -> None:
    contract = json_contract(SCHEMA)
    good = [single(f"row {index}", json.dumps({"vendor": "Acme", "total": index})) for index in range(5)]
    broken = [single("bad total", '{"vendor": "Acme", "total": "lots"}'), single("prose", "Acme, 12 EUR")]
    names = preset("extract").checks
    schema, fields = run_answer_checks(names, contract, [*good, *broken])
    assert (schema.check, schema.status, schema.count) == ("answers_match_schema", "warning", 2)
    assert "$.total" in schema.table[0][1] and schema.table[1][1] == "not valid JSON"
    assert (fields.check, fields.status, fields.examples) == ("fields_filled", "warning", ("due",))
    assert ("due", "0 of 6 (0%)") in fields.table
    clean = run_answer_checks(names, contract, [single("a", '{"vendor": "A", "total": 1, "due": "2026-01-01"}')])
    assert [finding.status for finding in clean] == ["ok", "ok"]
    assert [finding.status for finding in run_answer_checks(names, label_set(["a", "b"]), good)] == [
        "skipped",
        "skipped",
    ]


def test_an_extractor_proposes_its_schema_from_json_answers_and_scores_v0_field_by_field(harness: Harness) -> None:
    created = create_extractor(harness)
    assert (created["preset"], created["slug"]) == ("extract", SLUG)
    assert created["mapping"]["template"] == {"input_column": "text", "label_column": "fields"}
    schema = created["contract"]["json_schema"]
    assert list(schema["properties"]) == ["vendor", "total", "due"]
    assert schema["properties"]["due"] == {"type": ["null", "string"]} or schema["properties"]["due"] == {
        "type": ["string", "null"]
    }
    assert [item["name"] for item in created["graders"]] == ["json_field_match", "json_valid"]
    v0 = versions(harness, SLUG)[0]
    assert (v0["view"], v0["main_metric"], v0["status"]) == ("extract", "json_field_match", "evaluating")
    assert "Extract the fields" in v0["instructions"] and '"vendor"' in v0["instructions"]
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None
    assert claim["params"]["answer_tokens"] == 512
    assert claim["params"]["prompting"]["contract"]["schema"] == schema
    splits = held_out(harness, claim["job_id"])
    assert json.loads(splits["eval"][0].expected).keys() == {"vendor", "total", "due"}
    answers = {
        name: [
            wrong_vendor(row.expected) if name == "eval" and index == 0 else row.expected
            for index, row in enumerate(rows)
        ]
        for name, rows in splits.items()
    }
    body = {"token": claim["token"], "result": {"metrics": TIMING, "answers": answers}, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    scored = versions(harness, SLUG)[0]
    rows = scored["held_out"]["examples"]
    fields = {item["field"]: item["accuracy"] for item in scored["held_out"]["fields"]}
    assert fields["vendor"] == (rows - 1) / rows and fields["total"] == 1.0
    assert scored["held_out"]["fields_all_right"] == (rows - 1) / rows
    assert scored["score"] == 1 - 1 / (3 * rows)
    found = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()
    first = found["examples"][0]["version"]["fields"]
    assert first[0] == {
        "field": "vendor",
        "expected": json.loads(splits["eval"][0].expected)["vendor"],
        "answer": "Someone else",
        "right": False,
    }
    assert all(item["right"] for item in first[1:])
    assert first[1]["expected"] == json.dumps(json.loads(splits["eval"][0].expected)["total"])


def test_an_extractor_takes_a_schema_and_refuses_labels_or_data_without_json(harness: Harness) -> None:
    dataset = blank_dataset(harness.client)
    refused = harness.client.post("/api/models", json={"name": "Nothing", "preset": "extract", "dataset": dataset})
    assert refused.status_code == 409 and "needs a JSON schema" in refused.json()["detail"]
    labels = {"name": "Labels", "preset": "extract", "dataset": dataset, "labels": ["a", "b"]}
    assert harness.client.post("/api/models", json=labels).status_code == 409
    body = {
        "name": "Given",
        "preset": "extract",
        "dataset": dataset,
        "contract": {"kind": "json", "json_schema": SCHEMA},
    }
    given = harness.client.post("/api/models", json=body)
    assert given.status_code == 201, given.text
    assert given.json()["contract"]["json_schema"] == SCHEMA
    assert versions(harness, "given")[0]["status"] == "ready"


def test_a_trained_extractor_keeps_the_schema_in_its_prompt_and_is_held_to_it(harness: Harness) -> None:
    create_extractor(harness)
    answer_all(harness)
    trained = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100})
    assert trained.status_code == 201, trained.text
    assert trained.json()["instructions"].startswith("Extract the fields as one JSON object")
    assert '"vendor"' in trained.json()["instructions"]
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    body = {
        "token": claim["token"],
        "result": {"summary": {"epochs": 1}},
        "outputs": {"adapter": harness.upload(fake_adapter(), "adapter", "tar", "adapter")},
    }
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    answer_all(harness)
    assert versions(harness, SLUG)[1]["status"] == "ready"
    assert harness.client.post(f"/api/models/{SLUG}/versions/1/promote").status_code == 200
    headers = bearer(harness, ("custom", SLUG))
    chat = {"model": SLUG, "messages": [{"role": "user", "content": "Invoice 9 from Vendor 2 for 109 EUR"}]}
    harness.backend.output = '{"vendor": "Vendor 2", "total": "a lot"}'
    mismatch = harness.client.post("/v1/chat/completions", headers=headers, json=chat)
    assert mismatch.status_code == 422
    constraint = harness.backend.requests[-1].constraint
    assert constraint is not None and constraint.json_schema is not None
    assert list(constraint.json_schema["properties"]) == ["vendor", "total", "due"]
    harness.backend.output = '{"vendor": "Vendor 2", "total": 109, "due": null}'
    assert harness.client.post("/v1/chat/completions", headers=headers, json=chat).status_code == 200


def test_answer_checks_run_on_the_models_latest_data(harness: Harness) -> None:
    assert (
        harness.client.post("/api/models", json={"name": "x", "dataset": blank_dataset(harness.client)}).status_code
        == 201
    )
    assert harness.client.get("/api/models/x/answer-checks").json() == {
        "dataset_version_number": None,
        "rows": 0,
        "checks": [],
    }
    create_extractor(harness)
    found = harness.client.get(f"/api/models/{SLUG}/answer-checks").json()
    assert found["rows"] == 120 and found["dataset_version_number"] == 1
    statuses = {check["check"]: check["status"] for check in found["checks"]}
    assert statuses == {"answers_match_schema": "ok", "fields_filled": "ok"}
    narrower = SCHEMA | {"properties": {**SCHEMA["properties"], "total": {"type": "string"}}}
    changed = harness.client.put(
        f"/api/models/{SLUG}/contract", json={"contract": {"kind": "json", "json_schema": narrower}}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["preset"] == "extract"
    broken = harness.client.get(f"/api/models/{SLUG}/answer-checks").json()["checks"][0]
    assert (broken["status"], broken["count"]) == ("warning", 120)
    assert harness.client.get("/api/models/x/answer-checks").json()["checks"] == []


def test_the_contract_can_move_a_model_to_extract_and_refuses_a_preset_that_does_not_fit(harness: Harness) -> None:
    dataset = blank_dataset(harness.client)
    assert harness.client.post("/api/models", json={"name": "Chat", "dataset": dataset}).status_code == 201
    contract = {"kind": "json", "json_schema": SCHEMA}
    moved = harness.client.put("/api/models/chat/contract", json={"contract": contract, "preset": "extract"})
    assert moved.status_code == 200, moved.text
    found = moved.json()
    assert (found["preset"], [item["name"] for item in found["graders"]]) == (
        "extract",
        ["json_field_match", "json_valid"],
    )
    refused = harness.client.put("/api/models/chat/contract", json={"contract": {"kind": "text"}, "preset": "extract"})
    assert refused.status_code == 409 and "JSON fields" in refused.json()["detail"]
    plain = harness.client.put("/api/models/chat/contract", json={"contract": contract | {"json_schema": SCHEMA}})
    assert plain.json()["preset"] == "extract"
    custom = harness.client.put("/api/models/chat/contract", json={"contract": contract, "preset": "custom"})
    assert custom.json()["preset"] == "custom"
    assert versions(harness, "chat")[0]["view"] == "free_text"


def test_the_output_suggestion_and_demo_data_offer_extract(harness: Harness) -> None:
    dataset = dataset_of(harness, "fields.jsonl", invoices_jsonl())
    suggestion = harness.client.get(f"/api/datasets/{dataset}/output").json()
    assert (suggestion["preset"], suggestion["contract"]["kind"]) == ("extract", "json")
    demos = {demo["file"]: demo for demo in harness.client.get("/api/demo-data").json()}
    demo = demos["demo_invoice_fields.jsonl"]
    assert (demo["task"], demo["labels"], demo["rows"]) == ("Extract", 0, 300)
    assert demos["demo_travel_intents.jsonl"]["task"] == "Classify"
    added = harness.client.post("/api/demo-data/demo_invoice_fields.jsonl")
    assert added.status_code in (200, 201), added.text
    made = harness.client.post("/api/datasets", json={"name": "Demo invoices", "source_id": added.json()["id"]})
    assert made.status_code == 201, made.text
    demo_suggestion = harness.client.get(f"/api/datasets/{made.json()['slug']}/output").json()
    assert demo_suggestion["preset"] == "extract"
    properties = demo_suggestion["contract"]["json_schema"]["properties"]
    assert list(properties) == ["vendor", "invoice_number", "total", "currency", "due_date", "purchase_order"]
    assert properties["total"] == {"type": "number"}
