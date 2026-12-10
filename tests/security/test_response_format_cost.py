import json
import subprocess
import sys
from typing import Any

import pytest

from minibrain.serve.structured import MAX_SPREAD, TOO_COMPLEX, finite_choices, schema_problem, violation
from minibrain.tasks.contracts import ContractError, json_contract
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base

SELF_TWICE: dict[str, Any] = {"enum": [{}], "oneOf": [{"$ref": "#"}, {"$ref": "#"}]}
SELF_THRICE: dict[str, Any] = {"enum": [{}], "anyOf": [{"$ref": "#"}] * 3, "not": {"$ref": "#"}}


def chain(levels: int, branches: int) -> dict[str, Any]:
    links = {f"a{n}": {"enum": [{}], "oneOf": [{"$ref": f"#/$defs/a{n + 1}"}] * branches} for n in range(levels)}
    return {"$defs": links | {f"a{levels}": {"enum": [{}]}}, "$ref": "#/$defs/a0"}


EXPLODING = {"self, twice": SELF_TWICE, "self, three ways": SELF_THRICE, "acyclic chain": chain(40, 2)}
BOMB = {"enum": [{}], "oneOf": [{"$ref": "#/$defs/bomb"}, {"$ref": "#/$defs/bomb"}]}
NESTED = {"type": "object", "properties": {"field": {"$ref": "#/$defs/bomb"}}, "$defs": {"bomb": BOMB}}
TREE = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "children": {"type": "array", "items": {"$ref": "#"}}},
}


def chat_with(schema: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {"model": BASE, "messages": [{"role": "user", "content": "Answer {}"}]}
    return body | {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}}


@pytest.mark.parametrize("label", sorted(EXPLODING))
def test_a_response_format_that_branches_without_end_is_refused_before_generation(harness: Harness, label: str) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    harness.backend.output = "{}"
    found = harness.client.post(
        "/v1/chat/completions", json=chat_with(EXPLODING[label]), headers={"Authorization": f"Bearer {secret}"}
    )
    assert found.status_code == 400, found.text
    error = found.json()["error"]
    assert error["param"] == "response_format.json_schema.schema" and f"{MAX_SPREAD:,} subschemas" in error["message"]
    assert harness.backend.requests == []


@pytest.mark.parametrize("label", sorted(EXPLODING))
def test_a_contract_that_branches_without_end_is_refused(label: str) -> None:
    with pytest.raises(ContractError, match="subschemas to one value"):
        json_contract({"type": "object"} | EXPLODING[label])


def test_ordinary_recursive_and_shared_schemas_pass() -> None:
    pair = {"type": "object", "properties": {"left": {"$ref": "#"}, "right": {"$ref": "#"}}}
    shared = {"$defs": {"id": {"type": "integer"}}, "anyOf": [{"$ref": "#/$defs/id"}, {"type": "string"}]}
    for schema in (TREE, pair, shared, chain(10, 2)):
        assert schema_problem(schema) is None, schema
    assert violation(TREE, {"name": "a", "children": [{"name": "b", "children": []}]}) is None
    assert violation(TREE, {"name": 3}) == "$.name must be string"


@pytest.mark.parametrize(
    ("schema", "value"),
    [(SELF_TWICE, {}), (SELF_THRICE, {}), (chain(40, 2), {}), (NESTED, {"field": {}})],
    ids=["self, twice", "self, three ways", "acyclic chain", "nested under a property"],
)
def test_checking_an_answer_against_any_schema_stops_in_bounded_time(schema: dict[str, Any], value: Any) -> None:
    try:
        ran = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import json, sys, time\n"
                "from minibrain.serve.structured import finite_choices, violation\n"
                "schema, value = json.loads(sys.stdin.read())\n"
                "started = time.monotonic()\n"
                "checked = violation(schema, value)\n"
                "choices = finite_choices(schema)\n"
                "print(json.dumps({'checked': checked, 'choices': choices, 'seconds': time.monotonic() - started}))\n",
            ],
            input=json.dumps([schema, value]),
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("checking one answer against the schema ran for more than a minute")
    found = json.loads(ran.stdout)
    assert found["checked"] is not None and TOO_COMPLEX in found["checked"]
    assert found["choices"] is None
    assert found["seconds"] < 30


def test_ordinary_finite_choices_are_kept() -> None:
    schema = {"anyOf": [{"$ref": "#/$defs/yes"}, {"const": "no"}], "$defs": {"yes": {"const": "yes"}}}
    assert finite_choices(schema) == ('"yes"', '"no"')
