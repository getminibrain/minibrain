import hashlib
import json
from typing import Any

from minibrain.data.fakes import KEY_NAME, Faker
from minibrain.presets import presets
from minibrain.registry.models import Dataset
from minibrain.tasks.contracts import FREE_TEXT
from tests.conftest import Harness, listed_dataset

SQL = "SELECT text AS input, category AS label FROM tickets"


def tickets(rows: int = 120) -> bytes:
    lines = ["text,category"]
    for index in range(rows):
        label = ("billing", "bug", "account", "feature")[index % 4]
        contact = f" Mail ana{index % 3}@corp.io." if index % 10 == 0 else ""
        lines.append(f'"<p>Ticket {index:04d} <b>about</b> {label}</p>{contact}",{label}')
    return ("\n".join(lines) + "\n").encode()


def upload(harness: Harness, data: bytes, name: str = "tickets.csv") -> dict[str, Any]:
    response = harness.client.post("/api/sources", files={"file": (name, data, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()


def create(harness: Harness, **extra: Any) -> dict[str, Any]:
    source = upload(harness, tickets())
    body = {"name": "Tickets", "source_id": source["id"], "sql": SQL, **extra}
    response = harness.client.post("/api/datasets", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def version_rows(harness: Harness, version_id: int) -> list[dict[str, Any]]:
    return harness.client.get(f"/api/dataset-versions/{version_id}/rows?rows=500").json()["rows"]


STEPS = [
    {"step": "strip_html"},
    {"step": "pii_scrub", "actions": {"EMAIL_ADDRESS": "fake"}},
]


def test_a_dataset_saves_its_steps_and_its_version_records_what_they_did(harness: Harness) -> None:
    created = create(harness, steps=STEPS)
    assert [step["step"] for step in created["steps"]] == ["strip_html", "pii_scrub"]
    version = created["dataset_version"]
    assert [(step["step"], step["changed"]) for step in version["steps"]] == [("strip_html", 120), ("pii_scrub", 12)]
    assert version["steps"][1]["detail"] == "Replaced 12 email addresses with fakes."
    rows = version_rows(harness, version["id"])
    texts = [row["input"] for row in rows]
    assert not any("<p>" in text or "ana0@corp.io" in text for text in texts)
    fake = Faker(harness.settings.secret(KEY_NAME)).fake("EMAIL_ADDRESS", "ana0@corp.io")
    assert sum(fake in text for text in texts) == 4
    personal = next(item for item in version["checks"] if item["check"] == "personal_data")
    assert "The email addresses are fakes the scrub step put in" in personal["detail"]
    assert created["changed"] == {"data": False, "query": False, "dataset": False}


def test_changing_steps_makes_the_next_version_and_unsaved_steps_show_as_changed(harness: Harness) -> None:
    created = create(harness)
    assert created["steps"] == [] and created["dataset_version"]["steps"] == []
    response = harness.client.put("/api/datasets/tickets/mapping", json={"sql": SQL, "steps": STEPS})
    assert response.status_code == 200, response.text
    second = response.json()["dataset_version"]
    assert second["number"] == 2 and len(second["steps"]) == 2
    kept = harness.client.put("/api/datasets/tickets/mapping", json={"sql": SQL})
    assert kept.json()["steps"] == response.json()["steps"]
    with harness.sessions() as session:
        dataset = session.query(Dataset).filter_by(slug="tickets").one()
        dataset.steps = [{"step": "strip_html"}]
        session.commit()
    summary = listed_dataset(harness.client, "tickets")
    assert summary["changed"]["query"] is True
    cleared = harness.client.put("/api/datasets/tickets/mapping", json={"sql": SQL, "steps": []})
    assert cleared.json()["steps"] == [] and cleared.json()["dataset_version"]["steps"] == []


def test_chunking_past_the_row_limit_or_bad_steps_are_refused(harness: Harness) -> None:
    create(harness)
    bad = harness.client.put(
        "/api/datasets/tickets/mapping", json={"sql": SQL, "steps": [{"step": "chunk", "size": 400, "overlap": 300}]}
    )
    assert bad.status_code == 422 and "overlap" in bad.json()["detail"]
    pattern = harness.client.put(
        "/api/datasets/tickets/mapping", json={"sql": SQL, "recognisers": [{"name": "ID", "pattern": "("}]}
    )
    assert pattern.status_code == 422 and "regular expression" in pattern.json()["detail"]
    harness.client.put("/api/settings/data", json={"row_limit": 100})
    long_sql = "SELECT repeat(text || ' ', 20) AS input, category AS label FROM tickets LIMIT 90"
    chunked = harness.client.put(
        "/api/datasets/tickets/mapping",
        json={"sql": long_sql, "steps": [{"step": "chunk", "size": 200, "overlap": 0}]},
    )
    assert chunked.status_code == 409 and "The steps make" in chunked.json()["detail"]


def test_custom_patterns_feed_the_checks_and_the_scrub(harness: Harness) -> None:
    source = upload(
        harness, b"text,category\n" + b"".join(f"case CUST-{i:06d} help,{'ab'[i % 2]}\n".encode() for i in range(40))
    )
    body = {
        "name": "Cases",
        "source_id": source["id"],
        "sql": "SELECT text AS input, category AS label FROM tickets",
        "recognisers": [{"name": "customer id", "pattern": r"CUST-\d{6}"}],
    }
    created = harness.client.post("/api/datasets", json=body).json()
    assert created["recognisers"] == [{"name": "CUSTOMER_ID", "pattern": r"CUST-\d{6}"}]
    check = next(item for item in created["dataset_version"]["checks"] if item["check"] == "personal_data")
    assert check["entities"] == [{"entity": "CUSTOMER_ID", "label": "customer id", "rows": 40, "values": 40}]
    assert check["highlights"][0][1]["entity"] == "CUSTOMER_ID"
    shape = harness.client.post(
        "/api/query/shape",
        json={"sql": body["sql"], "recognisers": [{"name": "CUSTOMER_ID", "pattern": r"CUST-\d{6}"}]},
    ).json()
    quick = next(item for item in shape["checks"] if item["check"] == "personal_data")
    assert quick["entities"][0]["rows"] == 40
    scrubbed = harness.client.put(
        "/api/datasets/cases/mapping",
        json={"sql": body["sql"], "steps": [{"step": "pii_scrub", "actions": {"CUSTOMER_ID": "mask"}}]},
    ).json()
    rows = version_rows(harness, scrubbed["dataset_version"]["id"])
    assert {row["input"] for row in rows} == {"case [customer id] help"}


def test_version_checks_report_near_duplicates(harness: Harness) -> None:
    lines = ["text,category"]
    for index in range(30):
        code = hashlib.sha256(str(index).encode()).hexdigest()[:16]
        base = f"order {code} was charged twice and the refund never reached the bank account"
        lines += [f"{base},{'ab'[index % 2]}", f"{base} ok,{'ab'[index % 2]}"]
    source = upload(harness, ("\n".join(lines) + "\n").encode())
    created = harness.client.post("/api/datasets", json={"name": "Cards", "source_id": source["id"], "sql": SQL}).json()
    near = next(item for item in created["dataset_version"]["checks"] if item["check"] == "near_duplicates")
    assert (near["status"], near["count"], near["columns"]) == ("warning", 30, ["Input", "Nearly repeats"])
    harness.client.put("/api/settings/data", json={"checks_off": ["near_duplicates"]})
    again = harness.client.put(
        "/api/datasets/cards/mapping", json={"sql": SQL, "steps": [{"step": "dedupe_near", "threshold": 0.8}]}
    ).json()["dataset_version"]
    assert again["rows"] == 30
    assert next(item for item in again["checks"] if item["check"] == "near_duplicates")["status"] == "off"


def roles(transcript: dict[str, Any]) -> list[str]:
    return [message["role"] for message in transcript["messages"]]


def test_the_preview_shows_examples_as_training_chats_after_the_steps(harness: Harness) -> None:
    upload(harness, tickets())
    response = harness.client.post("/api/query/transcripts", json={"sql": SQL, "steps": STEPS})
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["rows"] == 120 and found["preset"] == "classify" and found["model"] is None
    assert len(found["transcripts"]) == 10
    first = found["transcripts"][0]
    assert roles(first) == ["system", "user", "assistant"]
    assert (
        first["messages"][0]["content"]
        == found["system"]
        == presets()["classify"].instructions(FREE_TEXT, trained=True)
    )
    assert first["messages"][1]["content"].startswith("Ticket 0000 about billing\nMail ")
    assert "@example." in first["messages"][1]["content"]
    assert first["changed_by"] == ["strip_html", "pii_scrub"]
    assert [step["step"] for step in found["steps"]] == ["strip_html", "pii_scrub"]
    plain = harness.client.post("/api/query/transcripts", json={"sql": SQL}).json()
    assert plain["transcripts"][0]["messages"][1]["content"].startswith("<p>Ticket 0000")
    assert plain["steps"] == []


def test_the_transcripts_use_each_presets_training_prompt(harness: Harness) -> None:
    upload(harness, tickets())
    for key, preset in presets().items():
        found = harness.client.post("/api/query/transcripts", json={"sql": SQL, "preset": key}).json()
        assert found["preset"] == key
        transcript = found["transcripts"][0]
        assert roles(transcript) == ["system", "user", "assistant"]
        assert transcript["messages"][0]["content"] == found["system"]
        assert found["system"] and "{labels}" not in found["system"] and "{schema}" not in found["system"]
        if key == "classify":
            assert found["system"] == preset.instructions(FREE_TEXT, trained=True)
        assert transcript["messages"][2]["content"] == "billing"
    unknown = harness.client.post("/api/query/transcripts", json={"sql": SQL, "preset": "nope"})
    assert unknown.status_code == 404


def test_a_chat_dataset_previews_every_turn_after_the_system_prompt(harness: Harness) -> None:
    turns = [
        {"role": "system", "content": "Dropped by the dataset."},
        {"role": "user", "content": "Hi, my order is late"},
        {"role": "assistant", "content": "Where is it going?"},
        {"role": "user", "content": "France"},
        {"role": "assistant", "content": "It reaches France in five days."},
    ]
    data = ("\n".join(json.dumps({"messages": turns}) for _ in range(20)) + "\n").encode()
    upload(harness, data, "support.jsonl")
    found = harness.client.post(
        "/api/query/transcripts", json={"sql": "SELECT messages FROM support", "preset": "general"}
    ).json()
    transcript = found["transcripts"][0]
    assert roles(transcript) == ["system", "user", "assistant", "user", "assistant"]
    assert transcript["messages"][0]["content"] == presets()["general"].instructions(FREE_TEXT, trained=True)
    assert [message["content"] for message in transcript["messages"][1:]] == [turn["content"] for turn in turns[1:]]


def test_a_dataset_and_its_versions_preview_as_its_model_trains(harness: Harness) -> None:
    created = create(harness, steps=STEPS)
    model = harness.client.post(
        "/api/models",
        json={"dataset": "tickets", "preset": "classify", "name": "Triage", "instructions": "Sort the ticket."},
    )
    assert model.status_code == 201, model.text
    slug = model.json()["slug"]
    detail = harness.client.get(f"/api/models/{slug}").json()
    personal = next(item for item in detail["dataset_version"]["checks"] if item["check"] == "personal_data")
    assert personal["entities"] and personal["highlights"] == []
    on_dataset = listed_dataset(harness.client, "tickets")["dataset_version"]["checks"]
    assert next(item for item in on_dataset if item["check"] == "personal_data")["highlights"]
    found = harness.client.post("/api/datasets/tickets/query/transcripts", json={"sql": SQL, "steps": STEPS}).json()
    assert (found["model"], found["preset"]) == (slug, "classify")
    saved = harness.client.get(f"/api/dataset-versions/{created['dataset_version']['id']}/transcripts").json()
    assert saved["model"] == slug and len(saved["transcripts"]) == 10
    assert saved["transcripts"][0]["messages"][0]["content"] == saved["system"]
    assert "<p>" not in saved["transcripts"][0]["messages"][1]["content"]
    as_preset = harness.client.get(
        f"/api/dataset-versions/{created['dataset_version']['id']}/transcripts?preset=rewrite"
    ).json()
    assert as_preset["model"] is None and as_preset["preset"] == "rewrite"


def test_data_settings_say_which_model_finds_names(harness: Harness) -> None:
    assert harness.client.get("/api/settings/data").json()["names"]["model"] is None
