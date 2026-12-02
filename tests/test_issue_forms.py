from pathlib import Path
from typing import Any

import yaml

FORMS = Path(__file__).resolve().parent.parent / ".github" / "ISSUE_TEMPLATE"
FIELD_TYPES = {"input", "textarea", "dropdown", "checkboxes", "markdown"}
MOST_FIELDS = 5
DISCUSSIONS = "https://github.com/getminibrain/minibrain/discussions/"


def forms() -> dict[str, dict[str, Any]]:
    return {path.name: yaml.safe_load(path.read_text()) for path in sorted(FORMS.glob("*.yml"))}


def test_bug_and_feature_forms_are_short_and_ask_for_the_version_first() -> None:
    found = forms()
    issue_forms = {name: form for name, form in found.items() if name != "config.yml"}
    assert set(issue_forms) == {"bug.yml", "feature_request.yml"}
    assert {form["labels"][0] for form in issue_forms.values()} == {"bug", "enhancement"}
    for name, form in issue_forms.items():
        assert form["name"] and form["description"], name
        body = form["body"]
        ids = [field["id"] for field in body]
        assert ids[0] == "version" and len(ids) == len(set(ids)) and len(ids) <= MOST_FIELDS, name
        assert all(field["type"] in FIELD_TYPES and field["attributes"]["label"] for field in body), name
        assert body[0]["validations"]["required"] is True, name


def test_blank_issues_are_off_and_questions_go_to_discussions() -> None:
    config = forms()["config.yml"]
    assert config["blank_issues_enabled"] is False
    assert [link["name"] for link in config["contact_links"]] == ["Questions", "Ideas"]
    assert all(link["url"].startswith(DISCUSSIONS) and link["about"] for link in config["contact_links"])
