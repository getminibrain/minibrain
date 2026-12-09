import csv
import io
import os
from pathlib import Path
from typing import Any

import pytest

from minibrain.data.fakes import FIRST_NAMES, KEY_NAME, Faker
from minibrain.data.names_models import MODEL_ENV, SMALL
from minibrain.data.personal import scanner
from tests.conftest import Harness

pytestmark = pytest.mark.pii

PERSONAL = [
    ("Hi, this is Maria Garcia. Write to maria.garcia@example.com or call +44 20 7946 0958.", "billing"),
    ("Please send the invoice to John Smith, 221B Baker Street, London NW1 6XE.", "billing"),
    ("Angela Weber called from Berlin about her refund; ring her back on 030 12345678.", "refund"),
    ("Ship the replacement to 1600 Pennsylvania Avenue NW, Washington for Peter Novak.", "shipping"),
    ("My new address is 10 Downing Street, London. Thanks, Oliver Brown.", "account"),
    ("Sofia Rossi from Madrid asked about the order; her email is sofia.rossi@example.org.", "shipping"),
]
CLEAN = [
    ("The app crashes when I open the settings page.", "bug"),
    ("Order 4155550123 is late; please check the tracking.", "shipping"),
    ("I would like a refund for the annual plan.", "refund"),
    ("How do I export my invoices as a spreadsheet?", "billing"),
    ("The dark theme makes the charts hard to read.", "bug"),
    ("Can I change the email on my account?", "account"),
]
FOUND = [
    "Maria Garcia",
    "maria.garcia@example.com",
    "+44 20 7946 0958",
    "John Smith",
    "London",
    "Angela Weber",
    "Berlin",
    "030 12345678",
    "Washington",
    "Peter Novak",
    "Sofia Rossi",
    "Madrid",
    "sofia.rossi@example.org",
]
MASK_EVERYTHING = {"PERSON": "mask", "LOCATION": "mask", "EMAIL_ADDRESS": "mask", "PHONE_NUMBER": "mask"}


def tickets(rows: list[tuple[str, str]], copies: int = 3) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["text", "intent"])
    for index in range(copies):
        writer.writerows([(f"{text} Ref {index}.", label) for text, label in rows])
    return out.getvalue().encode()


def dataset(harness: Harness, name: str, rows: list[tuple[str, str]], actions: dict[str, str]) -> dict[str, Any]:
    upload = harness.client.post("/api/sources", files={"file": (f"{name}.csv", tickets(rows), "text/csv")})
    assert upload.status_code == 201, upload.text
    body = {
        "name": name,
        "source_id": upload.json()["id"],
        "sql": f"SELECT text AS input, intent AS label FROM {upload.json()['table']}",
        "steps": [{"step": "pii_scrub", "actions": actions}],
    }
    created = harness.client.post("/api/datasets", json=body)
    assert created.status_code == 201, created.text
    return created.json()


def saved_inputs(harness: Harness, version: dict[str, Any]) -> list[str]:
    found = harness.client.get(f"/api/dataset-versions/{version['id']}/rows?rows=500")
    assert found.status_code == 200, found.text
    return [row["input"] for row in found.json()["rows"]]


def check(version: dict[str, Any], name: str) -> dict[str, Any]:
    return next(item for item in version["checks"] if item["check"] == name)


def test_the_scrub_step_masks_names_places_emails_and_phone_numbers(harness: Harness, presidio: str) -> None:
    version = dataset(harness, "Personal tickets", PERSONAL, MASK_EVERYTHING)["dataset_version"]
    inputs = saved_inputs(harness, version)
    joined = "\n".join(inputs)
    assert [value for value in FOUND if value in joined] == []
    assert any("Hi, this is [name]. Write to [email address] or call [phone number]." in text for text in inputs)
    assert sum("[phone number]" in text for text in inputs) == 6
    assert sum("[email address]" in text for text in inputs) == 6
    assert sum("[place]" in text for text in inputs) >= 12
    assert sum(text.count("[name]") for text in inputs) >= 18
    [scrub] = version["steps"]
    assert scrub["changed"] == 18
    assert "masked" in scrub["detail"] and "names" in scrub["detail"] and "places" in scrub["detail"]


def test_the_personal_data_check_finds_names_with_presidio(harness: Harness, presidio: str) -> None:
    version = dataset(harness, "Unscrubbed tickets", PERSONAL + CLEAN, {"PERSON": "keep"})["dataset_version"]
    found = check(version, "personal_data")
    assert found["status"] == "warning"
    assert f"Presidio ({presidio})" in found["detail"]
    kinds = {kind for row in found["table"] for kind in row[1].split(", ")}
    assert {"name", "place", "email address", "phone number"} <= kinds


def test_clean_text_has_nothing_to_find_or_scrub(harness: Harness, presidio: str) -> None:
    version = dataset(harness, "Clean tickets", CLEAN, MASK_EVERYTHING)["dataset_version"]
    [scrub] = version["steps"]
    assert (scrub["changed"], scrub["detail"]) == (0, "Found nothing to scrub.")
    assert check(version, "personal_data")["status"] == "ok"
    inputs = saved_inputs(harness, version)
    assert sorted({text.rsplit(" Ref ", 1)[0] for text in inputs}) == sorted(text for text, _ in CLEAN)


def test_names_become_consistent_fake_names(harness: Harness, presidio: str) -> None:
    version = dataset(harness, "Faked tickets", PERSONAL, {"PERSON": "fake"})["dataset_version"]
    inputs = saved_inputs(harness, version)
    faker = Faker(harness.settings.secret(KEY_NAME))
    fake = faker.fake("PERSON", "Maria Garcia")
    assert fake != "Maria Garcia" and fake.split()[0] in FIRST_NAMES
    assert sum(fake in text for text in inputs) == 3
    assert not any("Maria Garcia" in text or "Peter Novak" in text for text in inputs)


def test_a_model_downloaded_into_the_home_folder_is_the_one_used(
    harness: Harness, presidio: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = Path(os.environ[MODEL_ENV])
    target = harness.settings.home / "pii" / SMALL
    target.parent.mkdir(parents=True)
    target.symlink_to(source, target_is_directory=True)
    monkeypatch.delenv(MODEL_ENV)
    status = harness.client.get("/api/settings/data").json()["names"]
    assert (status["model"], status["source"], status["version"]) == (SMALL, "download", "3.7.1")
    spans = scanner(home=harness.settings.home).spans(["Angela Weber flew to Berlin."])[0]
    assert {span.entity for span in spans} == {"PERSON", "LOCATION"}
