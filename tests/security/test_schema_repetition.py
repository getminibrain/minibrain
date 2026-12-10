from typing import Any

import pytest

from minibrain.serve.structured import MAX_COUNT, MAX_REPEAT, schema_problem
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base

TOO_MANY: list[dict[str, Any]] = [
    {"type": "string", "maxLength": MAX_COUNT + 1},
    {"type": "string", "minLength": 1_000_000_000},
    {"type": "array", "maxItems": MAX_COUNT + 1},
    {"type": "array", "minItems": MAX_COUNT + 1},
    {"type": "object", "maxProperties": MAX_COUNT + 1},
    {"type": "object", "properties": {"code": {"type": "string", "pattern": f"^a{{{MAX_REPEAT + 1}}}$"}}},
    {"type": "string", "pattern": f"^(ab){{2,{MAX_REPEAT + 1}}}$"},
    {"type": "string", "pattern": "^x{1000000,}$"},
]
WITHIN: list[dict[str, Any]] = [
    {"type": "string", "maxLength": MAX_COUNT},
    {"type": "array", "minItems": 0, "maxItems": 100},
    {"type": "string", "pattern": f"^[0-9]{{3,{MAX_REPEAT}}}$"},
    {"type": "string", "pattern": r"^\{99999\}$"},
]


@pytest.mark.parametrize("schema", TOO_MANY)
def test_a_schema_that_repeats_too_much_is_refused(schema: dict[str, Any]) -> None:
    assert schema_problem(schema) is not None


@pytest.mark.parametrize("schema", WITHIN)
def test_a_schema_within_the_repetition_bounds_passes(schema: dict[str, Any]) -> None:
    assert schema_problem(schema) is None


def test_a_response_format_that_repeats_too_much_is_a_400_before_any_engine(harness: Harness) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 1_000_000_000}}}
    body = {"model": BASE, "messages": [{"role": "user", "content": "hi"}]}
    body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
    found = harness.client.post("/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {secret}"})
    assert found.status_code == 400 and "maxLength" in found.json()["error"]["message"]
    assert harness.backend.requests == []
