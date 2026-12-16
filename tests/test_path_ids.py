import math
from typing import Any

import pytest
from fastapi import HTTPException

from minibrain.api.sorting import Keyset
from minibrain.registry.models import Job, Version
from tests.conftest import Harness

HUGE = "99999999999999999999999"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", f"/api/jobs/{HUGE}"),
        ("get", f"/api/jobs/-{HUGE}"),
        ("delete", f"/api/dataset-folders/{HUGE}"),
        ("get", f"/api/sources/{HUGE}"),
        ("delete", f"/api/me/sessions/{HUGE}"),
    ],
)
def test_ids_beyond_64_bits_are_not_found(harness: Harness, method: str, path: str) -> None:
    response = harness.client.request(method.upper(), path)
    assert response.status_code == 404, response.text


def test_ids_within_64_bits_still_reach_the_route(harness: Harness) -> None:
    assert harness.client.get(f"/api/jobs/{2**63 - 1}").status_code == 404
    assert harness.client.get("/api/jobs/abc").status_code == 422


@pytest.mark.parametrize(
    "query",
    [
        {"q": "²"},
        {"q": HUGE},
        {"id": HUGE},
    ],
)
def test_job_filters_with_odd_or_huge_numbers_answer_without_a_server_error(
    harness: Harness, query: dict[str, str]
) -> None:
    assert harness.client.get("/api/jobs", params=query).status_code in (200, 422)


@pytest.mark.parametrize("query", [{"key": "²"}, {"key": HUGE}, {"version": "m@²"}, {"version": f"m@{HUGE}"}])
def test_request_filters_with_odd_or_huge_numbers_find_nothing(harness: Harness, query: dict[str, str]) -> None:
    found = harness.client.get("/api/requests", params=query)
    assert found.status_code == 200 and found.json()["items"] == []


def test_a_body_number_too_large_for_the_database_answers_422(harness: Harness) -> None:
    response = harness.client.post("/api/notifications/read", json={"ids": [int(HUGE)]})
    assert response.status_code == 422 and "too large" in response.text


@pytest.mark.parametrize(("column", "value"), [(Job.id, 2**70), (Version.score, math.nan), (Version.score, math.inf)])
def test_a_cursor_with_a_value_no_column_holds_is_refused(column: Any, value: float) -> None:
    keyset = Keyset((column,), True)
    with pytest.raises(HTTPException) as refused:
        keyset.decode(keyset.encode([value]))
    assert refused.value.status_code == 422
