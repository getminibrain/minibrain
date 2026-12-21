import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from minibrain.api.access import CSRF_MISSING, Guard
from minibrain.api.key_reach import KEY_ROUTES
from minibrain.auth.accounts import CSRF_HEADER, SESSION_COOKIE, find_local
from minibrain.auth.roles import Role
from minibrain.registry.models import ApiKey, now
from minibrain.registry.service import KEY_PREFIX
from tests.conftest import Harness, blank_dataset, give_data, sign_in, tickets_csv
from tests.test_accounts import csrf
from tests.test_flow import SLUG, add_version, build_dataset, create_model, create_with_dataset, finish
from tests.test_teardown import BASE, add_base

ROUTE_ROLES = {
    ("GET", "/api/auth/session"): "public",
    ("POST", "/api/auth/login"): "public",
    ("POST", "/api/auth/logout"): "signed_in",
    ("POST", "/api/auth/setup"): "public",
    ("POST", "/api/auth/reset"): "public",
    ("GET", "/api/auth/oidc/start"): "public",
    ("GET", "/api/auth/oidc/callback"): "public",
    ("GET", "/api/me"): "signed_in",
    ("PATCH", "/api/me"): "signed_in",
    ("POST", "/api/me/password"): "signed_in",
    ("GET", "/api/me/sessions"): "signed_in",
    ("DELETE", "/api/me/sessions"): "signed_in",
    ("DELETE", "/api/me/sessions/{session_id}"): "signed_in",
    ("GET", "/api/accounts"): "admin",
    ("POST", "/api/accounts"): "admin",
    ("PATCH", "/api/accounts/{account_id}"): "admin",
    ("POST", "/api/accounts/bulk"): "admin",
    ("POST", "/api/accounts/{account_id}/password-link"): "admin",
    ("GET", "/api/models"): "viewer",
    ("POST", "/api/models"): "builder",
    ("PATCH", "/api/models/{name}"): "builder",
    ("PUT", "/api/models/{name}/avatar"): "builder",
    ("GET", "/api/models/{name}"): "viewer",
    ("DELETE", "/api/models/{name}"): "builder",
    ("GET", "/api/models/{name}/removal"): "admin",
    ("GET", "/api/compute/gateways"): "viewer",
    ("POST", "/api/models/{name}/duplicate"): "builder",
    ("POST", "/api/models/{name}/base"): "builder",
    ("GET", "/api/models/{name}/base-options"): "viewer",
    ("GET", "/api/rebases"): "viewer",
    ("GET", "/api/rebases/plan"): "builder",
    ("POST", "/api/rebases"): "builder",
    ("GET", "/api/rebases/{rebase_id}"): "viewer",
    ("POST", "/api/rebases/{rebase_id}/cancel"): "builder",
    ("POST", "/api/models/{name}/deploy"): "builder",
    ("GET", "/api/models/{name}/placement"): "viewer",
    ("GET", "/api/models/name"): "viewer",
    ("GET", "/api/reserved-names/{name}"): "viewer",
    ("POST", "/api/models/{name}/contract/check"): "builder",
    ("POST", "/api/models/{name}/instructions/tokens"): "builder",
    ("PUT", "/api/models/{name}/contract"): "builder",
    ("PUT", "/api/models/{name}/database"): "builder",
    ("GET", "/api/sql-databases"): "builder",
    ("PUT", "/api/models/{name}/label-proposal/dismissal"): "builder",
    ("PUT", "/api/models/{name}/graders"): "builder",
    ("PUT", "/api/models/{name}/promotion"): "builder",
    ("PUT", "/api/models/{name}/judge"): "builder",
    ("PUT", "/api/models/{name}/safety"): "builder",
    ("GET", "/api/models/{name}/versions/{number}/answers"): "builder",
    ("GET", "/api/models/{name}/answer-checks"): "builder",
    ("GET", "/api/models/{name}/index"): "viewer",
    ("PUT", "/api/models/{name}/index"): "builder",
    ("POST", "/api/models/{name}/index/sources"): "builder",
    ("DELETE", "/api/models/{name}/index/sources/{source_id}"): "builder",
    ("POST", "/api/models/{name}/index/files"): "builder",
    ("POST", "/api/models/{name}/index/sync"): "builder",
    ("GET", "/api/models/{name}/index/documents"): "builder",
    ("POST", "/api/models/{name}/index/search"): "builder",
    ("GET", "/api/settings/judge"): "viewer",
    ("PUT", "/api/settings/judge"): "admin",
    ("GET", "/api/settings/safety"): "viewer",
    ("PUT", "/api/settings/safety"): "admin",
    ("GET", "/api/presets"): "viewer",
    ("PUT", "/api/models/{name}/dataset"): "builder",
    ("PUT", "/api/models/{name}/mapping"): "builder",
    ("PUT", "/api/models/{name}/request-bodies"): "builder",
    ("POST", "/api/models/{name}/query"): "builder",
    ("GET", "/api/models/{name}/preview"): "builder",
    ("POST", "/api/models/{name}/dataset-versions"): "builder",
    ("GET", "/api/models/{name}/golden"): "builder",
    ("GET", "/api/models/{name}/file"): "builder",
    ("PUT", "/api/models/{name}/file"): "builder",
    ("GET", "/api/models/{name}/model.yaml"): "builder",
    ("POST", "/api/models/{name}/run"): "builder",
    ("GET", "/api/sources"): "builder",
    ("POST", "/api/sources"): "builder",
    ("GET", "/api/data/folders"): "builder",
    ("POST", "/api/data/mappings/parse"): "builder",
    ("POST", "/api/data/mappings/proposal"): "builder",
    ("POST", "/api/data/mappings/sql"): "builder",
    ("POST", "/api/sources/folders"): "builder",
    ("GET", "/api/demo-data"): "builder",
    ("POST", "/api/demo-data/{file}"): "builder",
    ("POST", "/api/demo-data"): "builder",
    ("PATCH", "/api/sources/{source_id}"): "builder",
    ("GET", "/api/sources/{source_id}/rows"): "builder",
    ("GET", "/api/sources/{source_id}/stats"): "builder",
    ("POST", "/api/query"): "builder",
    ("POST", "/api/query/shape"): "builder",
    ("POST", "/api/query/transcripts"): "builder",
    ("DELETE", "/api/query/runs/{run}"): "builder",
    ("DELETE", "/api/sources/{source_id}"): "builder",
    ("GET", "/api/datasets"): "builder",
    ("POST", "/api/datasets"): "builder",
    ("PATCH", "/api/datasets/{slug}"): "builder",
    ("PUT", "/api/datasets/{slug}/mapping"): "builder",
    ("GET", "/api/datasets/{slug}/preview"): "builder",
    ("GET", "/api/datasets/{slug}/output"): "builder",
    ("POST", "/api/datasets/{slug}/query"): "builder",
    ("POST", "/api/datasets/{slug}/schema"): "builder",
    ("POST", "/api/datasets/{slug}/schema/swap"): "builder",
    ("POST", "/api/datasets/{slug}/query/shape"): "builder",
    ("POST", "/api/datasets/{slug}/query/transcripts"): "builder",
    ("DELETE", "/api/datasets/{slug}"): "builder",
    ("GET", "/api/datasets/{slug}/versions"): "builder",
    ("POST", "/api/datasets/{slug}/versions"): "builder",
    ("GET", "/api/dataset-versions/{dataset_version_id}/diff/{other_id}"): "builder",
    ("GET", "/api/dataset-versions/{dataset_version_id}/diff/{other_id}/rows"): "builder",
    ("GET", "/api/dataset-versions/{dataset_version_id}/stats"): "builder",
    ("GET", "/api/dataset-versions/{dataset_version_id}/rows"): "builder",
    ("GET", "/api/dataset-versions/{dataset_version_id}/transcripts"): "builder",
    ("POST", "/api/dataset-versions/{dataset_version_id}/verify"): "builder",
    ("POST", "/api/dataset-versions/{dataset_version_id}/repair"): "builder",
    ("PUT", "/api/datasets/{slug}/checks/{check}/dismissal"): "builder",
    ("DELETE", "/api/datasets/{slug}/checks/{check}/dismissal"): "builder",
    ("GET", "/api/settings/data"): "builder",
    ("PUT", "/api/settings/data"): "admin",
    ("POST", "/api/settings/data/names-model"): "admin",
    ("GET", "/api/dataset-folders"): "builder",
    ("POST", "/api/dataset-folders"): "builder",
    ("PATCH", "/api/dataset-folders/{folder_id}"): "builder",
    ("PUT", "/api/dataset-folders/{folder_id}/parent"): "builder",
    ("DELETE", "/api/dataset-folders/{folder_id}"): "builder",
    ("PUT", "/api/datasets/{slug}/folder"): "builder",
    ("GET", "/api/connections"): "builder",
    ("POST", "/api/connections"): "admin",
    ("PUT", "/api/connections/{connection_id}"): "admin",
    ("DELETE", "/api/connections/{connection_id}"): "admin",
    ("POST", "/api/connections/test"): "admin",
    ("POST", "/api/connections/{connection_id}/test"): "admin",
    ("GET", "/api/connections/{connection_id}/tables"): "builder",
    ("GET", "/api/reference-models"): "builder",
    ("POST", "/api/reference-models"): "admin",
    ("PUT", "/api/reference-models/{reference_id}"): "admin",
    ("DELETE", "/api/reference-models/{reference_id}"): "admin",
    ("POST", "/api/reference-models/test"): "admin",
    ("POST", "/api/reference-models/{reference_id}/test"): "admin",
    ("GET", "/api/models/{name}/reference-runs"): "viewer",
    ("POST", "/api/models/{name}/reference-runs"): "builder",
    ("DELETE", "/api/models/{name}/reference-runs/{run_id}"): "builder",
    ("GET", "/api/upstream-routes"): "builder",
    ("POST", "/api/upstream-routes"): "admin",
    ("PUT", "/api/upstream-routes/{route_id}"): "admin",
    ("DELETE", "/api/upstream-routes/{route_id}"): "admin",
    ("GET", "/api/upstream-routes/{route_id}/calls"): "builder",
    ("POST", "/api/sources/upstream-route"): "builder",
    ("GET", "/api/models/{name}/labelling"): "builder",
    ("POST", "/api/models/{name}/labelling/estimate"): "builder",
    ("POST", "/api/models/{name}/labelling"): "builder",
    ("GET", "/api/labelling-runs"): "builder",
    ("GET", "/api/extensions"): "builder",
    ("POST", "/api/sources/s3"): "builder",
    ("POST", "/api/sources/database"): "builder",
    ("POST", "/api/sources/iceberg"): "builder",
    ("POST", "/api/sources/delta"): "builder",
    ("POST", "/api/sources/https"): "builder",
    ("PUT", "/api/sources/{source_id}/https"): "builder",
    ("POST", "/api/models/inspect"): "admin",
    ("POST", "/api/models/import"): "admin",
    ("POST", "/api/models/{name}/verify"): "admin",
    ("POST", "/api/models/{name}/repair"): "admin",
    ("POST", "/api/models/download-missing"): "admin",
    ("POST", "/api/models/{name}/reimport"): "admin",
    ("POST", "/api/models/{name}/relocate"): "admin",
    ("POST", "/api/models/{name}/recheck"): "admin",
    ("POST", "/api/models/{name}/retry"): "admin",
    ("POST", "/api/models/{name}/test"): "viewer",
    ("GET", "/api/catalog"): "viewer",
    ("POST", "/api/catalog/{catalog_id}/download"): "admin",
    ("POST", "/api/catalog/hub"): "admin",
    ("DELETE", "/api/catalog/{catalog_id}"): "admin",
    ("POST", "/api/catalog/sync"): "admin",
    ("GET", "/api/catalog/settings"): "viewer",
    ("PUT", "/api/catalog/settings"): "admin",
    ("GET", "/api/compute/pools"): "viewer",
    ("GET", "/api/problems"): "viewer",
    ("GET", "/api/problems/checks"): "viewer",
    ("GET", "/api/notifications"): "viewer",
    ("GET", "/api/product-feedback"): "viewer",
    ("POST", "/api/product-feedback"): "viewer",
    ("POST", "/api/notifications/read"): "viewer",
    ("POST", "/api/notifications/clear"): "viewer",
    ("GET", "/api/notifications/categories"): "viewer",
    ("PUT", "/api/notifications/categories/{category}"): "viewer",
    ("GET", "/api/compute/prices"): "viewer",
    ("PUT", "/api/compute/prices"): "admin",
    ("GET", "/api/compute/join-tokens"): "admin",
    ("POST", "/api/compute/join-tokens"): "admin",
    ("GET", "/api/compute/join-requests"): "admin",
    ("POST", "/api/compute/join-requests/{request_id}/approve"): "admin",
    ("POST", "/api/compute/join-requests/{request_id}/deny"): "admin",
    ("GET", "/api/compute/pools/{pool}/machines/{host}/metrics"): "viewer",
    ("GET", "/api/compute/pools/{pool}/settings"): "admin",
    ("PUT", "/api/compute/pools/{pool}/settings"): "admin",
    ("POST", "/api/compute/pools/{pool}/machines/{host}/drain"): "admin",
    ("POST", "/api/compute/pools/{pool}/machines/{host}/undrain"): "admin",
    ("DELETE", "/api/compute/pools/{pool}/machines/{host}"): "admin",
    ("GET", "/api/compute/engines/{engine_id}/log"): "viewer",
    ("POST", "/api/compute/engines/{engine_id}/restart"): "builder",
    ("GET", "/api/policies"): "admin",
    ("PUT", "/api/policies/{name}"): "admin",
    ("GET", "/api/settings/encryption"): "admin",
    ("PUT", "/api/settings/encryption"): "admin",
    ("POST", "/api/settings/encryption/test"): "admin",
    ("POST", "/api/settings/encryption/tasks"): "admin",
    ("GET", "/api/audit"): "admin",
    ("GET", "/api/audit/facets"): "admin",
    ("GET", "/api/audit/export"): "admin",
    ("GET", "/api/audit/chain"): "admin",
    ("POST", "/api/audit/chain/breaks/{break_id}/acknowledge"): "admin",
    ("GET", "/api/audit/{event_id}"): "admin",
    ("GET", "/api/models/{name}/versions"): "viewer",
    ("POST", "/api/models/{name}/versions"): "builder",
    ("DELETE", "/api/models/{name}/versions/{number}"): "builder",
    ("POST", "/api/models/{name}/versions/{number}/promote"): "builder",
    ("POST", "/api/models/{name}/versions/{number}/retry"): "builder",
    ("POST", "/api/models/{name}/versions/{number}/general"): "builder",
    ("GET", "/api/models/{name}/live-scoring"): "viewer",
    ("PUT", "/api/models/{name}/live-scoring"): "builder",
    ("GET", "/api/models/{name}/live-scores"): "viewer",
    ("GET", "/api/models/{name}/failure-modes"): "viewer",
    ("POST", "/api/models/{name}/failure-modes/{mode_id}/review"): "builder",
    ("POST", "/api/models/{name}/rescore"): "builder",
    ("GET", "/api/models/{name}/training-plan"): "viewer",
    ("GET", "/api/playground/models"): "viewer",
    ("GET", "/api/playground/status"): "viewer",
    ("POST", "/api/playground/unload"): "builder",
    ("POST", "/api/playground/chat/completions"): "viewer",
    ("GET", "/api/playground/presets"): "viewer",
    ("POST", "/api/playground/presets"): "viewer",
    ("PUT", "/api/playground/presets/{preset_id}"): "viewer",
    ("DELETE", "/api/playground/presets/{preset_id}"): "viewer",
    ("GET", "/api/playground/sessions"): "viewer",
    ("POST", "/api/playground/sessions"): "viewer",
    ("GET", "/api/playground/sessions/{chat_id}"): "viewer",
    ("PUT", "/api/playground/sessions/{chat_id}"): "viewer",
    ("DELETE", "/api/playground/sessions/{chat_id}"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/card"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/card.json"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/card.md"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/aibom.json"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/files"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/prompt-layout"): "viewer",
    ("GET", "/api/models/{name}/versions/{number}/exports"): "viewer",
    ("POST", "/api/models/{name}/versions/{number}/exports"): "builder",
    ("GET", "/api/models/{name}/overview"): "viewer",
    ("GET", "/api/models/{name}/traffic"): "viewer",
    ("GET", "/api/models/{name}/activity"): "viewer",
    ("PUT", "/api/models/{name}/versions/{number}/card"): "builder",
    ("PUT", "/api/models/{name}/versions/{number}/note"): "builder",
    ("GET", "/api/feedback"): "builder",
    ("GET", "/api/feedback/facets"): "builder",
    ("GET", "/api/feedback/untrained"): "builder",
    ("GET", "/api/feedback/{feedback_id}"): "builder",
    ("POST", "/api/feedback/{feedback_id}/review"): "builder",
    ("POST", "/api/feedback/{feedback_id}/assign"): "builder",
    ("POST", "/api/models/{name}/feedback"): "viewer",
    ("POST", "/api/models/{name}/suggested-labels"): "viewer",
    ("GET", "/api/models/{name}/feedback/summary"): "viewer",
    ("GET", "/api/models/{name}/feedback/training-rows"): "viewer",
    ("GET", "/api/models/{name}/feedback/pairs"): "viewer",
    ("POST", "/api/models/{name}/test-examples"): "builder",
    ("GET", "/api/models/{name}/test-examples"): "builder",
    ("DELETE", "/api/models/{name}/test-examples/{feedback_id}"): "builder",
    ("POST", "/api/models/{name}/test-examples/import"): "builder",
    ("POST", "/api/models/{name}/test-examples/from-dataset"): "builder",
    ("GET", "/api/models/{name}/golden-set"): "viewer",
    ("GET", "/api/models/{name}/golden-set/candidates"): "builder",
    ("POST", "/api/models/{name}/golden-set/score"): "builder",
    ("PUT", "/api/models/{name}/target"): "builder",
    ("GET", "/api/keys"): "builder",
    ("POST", "/api/keys"): "builder",
    ("PUT", "/api/keys/{key_id}/models"): "builder",
    ("PUT", "/api/keys/{key_id}/documents"): "builder",
    ("DELETE", "/api/keys/{key_id}"): "builder",
    ("GET", "/api/keys/expiry"): "builder",
    ("GET", "/api/jobs"): "viewer",
    ("GET", "/api/jobs/facets"): "viewer",
    ("GET", "/api/jobs/{job_id}"): "viewer",
    ("GET", "/api/jobs/{job_id}/events"): "viewer",
    ("GET", "/api/jobs/{job_id}/metrics"): "viewer",
    ("GET", "/api/jobs/{job_id}/usage"): "viewer",
    ("POST", "/api/jobs/cancel"): "builder",
    ("POST", "/api/jobs/retry"): "builder",
    ("POST", "/api/jobs/pause"): "builder",
    ("POST", "/api/jobs/resume"): "builder",
    ("POST", "/api/jobs/delete"): "builder",
    ("POST", "/api/jobs/{job_id}/cancel"): "builder",
    ("POST", "/api/jobs/{job_id}/pause"): "builder",
    ("POST", "/api/jobs/{job_id}/resume"): "builder",
    ("POST", "/api/jobs/{job_id}/retry"): "builder",
    ("GET", "/api/requests"): "viewer",
    ("GET", "/api/requests/facets"): "viewer",
    ("GET", "/api/requests/summary"): "viewer",
    ("GET", "/api/requests/overview"): "viewer",
    ("GET", "/api/requests/{request_id}"): "viewer",
    ("GET", "/api/artifacts/{artifact_id}"): "builder",
    ("GET", "/api/system/install"): "admin",
    ("GET", "/api/system/diagnostics"): "admin",
    ("GET", "/api/system"): "viewer",
    ("GET", "/api/system/whats-new"): "signed_in",
    ("GET", "/api/system/whats-new/screenshots/{name}"): "signed_in",
    ("GET", "/api/settings/storage"): "admin",
    ("PUT", "/api/settings/storage"): "admin",
    ("POST", "/api/settings/storage/test"): "admin",
    ("GET", "/api/system/infrastructure"): "viewer",
    ("POST", "/api/system/job-logs/purge"): "admin",
    ("GET", "/api/settings/job-logs"): "viewer",
    ("PUT", "/api/settings/job-logs"): "admin",
    ("GET", "/api/openapi/v1.json"): "viewer",
    ("GET", "/api/openapi/api.json"): "viewer",
}


def api_routes(routes: list[Any]) -> Iterator[APIRoute]:
    for route in routes:
        if hasattr(route, "original_router"):
            yield from api_routes(route.original_router.routes)
        elif isinstance(route, APIRoute) and route.path.startswith("/api/"):
            yield route


def guards_of(route: APIRoute) -> list[str]:
    return [found.call.name for found in route.dependant.dependencies if isinstance(found.call, Guard)]


def test_every_api_route_states_its_role(harness: Harness) -> None:
    found: dict[tuple[str, str], str] = {}
    for route in api_routes(harness.app.routes):
        guards = guards_of(route)
        methods = sorted(route.methods or ())
        assert len(guards) == 1, f"{methods} {route.path} needs one access guard, has {guards}"
        for method in methods:
            found[(method, route.path)] = guards[0]
    unlisted = sorted(set(found) - set(ROUTE_ROLES))
    assert not unlisted, f"add these routes and their roles to ROUTE_ROLES: {unlisted}"
    assert sorted(set(ROUTE_ROLES) - set(found)) == []
    assert {key: found[key] for key in ROUTE_ROLES} == ROUTE_ROLES


@dataclass
class Team:
    admin: TestClient
    builder: TestClient
    viewer: TestClient
    nobody: TestClient


def team_of(harness: Harness) -> Team:
    return Team(
        admin=harness.client,
        builder=harness.person(Role.BUILDER),
        viewer=harness.person(Role.VIEWER),
        nobody=harness.person(None),
    )


@pytest.fixture
def team(harness: Harness) -> Team:
    return team_of(harness)


def status(client: TestClient, method: str, path: str, body: Any = None) -> int:
    headers = csrf(client) if method != "GET" else {}
    return client.request(method, path, json=body, headers=headers).status_code


def triage_body(client: TestClient) -> dict[str, Any]:
    dataset = blank_dataset(client, csrf(client))
    return {"name": "Triage", "preset": "classify", "labels": ["billing", "bug"], "dataset": dataset}


def test_viewers_see_models_but_change_nothing(team: Team) -> None:
    assert status(team.builder, "POST", "/api/models", triage_body(team.builder)) == 201
    viewer = team.viewer
    assert status(viewer, "GET", "/api/models") == 200
    assert status(viewer, "GET", "/api/models/triage") == 200
    assert status(viewer, "GET", "/api/models") == 200
    assert status(viewer, "GET", "/api/jobs") == 200
    assert status(viewer, "GET", "/api/system/infrastructure") == 200
    refused = viewer.post("/api/models", json=triage_body(team.builder) | {"name": "Other"}, headers=csrf(viewer))
    assert refused.status_code == 403 and refused.json()["detail"] == "This needs the Builder role"
    assert status(viewer, "GET", "/api/sources") == 403
    assert status(viewer, "GET", "/api/models/triage/preview") == 403
    assert status(viewer, "GET", "/api/keys") == 403
    assert status(viewer, "GET", "/api/feedback") == 403
    assert status(viewer, "DELETE", "/api/models/triage") == 403
    assert status(viewer, "GET", "/api/policies") == 403
    assert status(viewer, "GET", "/api/accounts") == 403


def test_builders_build_but_do_not_run_the_install(team: Team) -> None:
    builder = team.builder
    assert status(builder, "POST", "/api/models", triage_body(builder)) == 201
    assert status(builder, "GET", "/api/sources") == 200
    assert status(builder, "GET", "/api/keys") == 200
    body = {"name": "app", "models": [{"kind": "custom", "key": "triage"}]}
    assert status(builder, "POST", "/api/keys", body) == 201
    assert status(builder, "POST", "/api/models/triage/deploy", {"deployed": True}) in {200, 409, 422}
    refused = builder.put("/api/policies/request_bodies", json={"value": True}, headers=csrf(builder))
    assert refused.status_code == 403 and refused.json()["detail"] == "This needs the Admin role"
    assert status(builder, "GET", "/api/audit") == 403
    assert status(builder, "GET", "/api/accounts") == 403
    assert status(builder, "GET", "/api/system/install") == 403
    assert status(builder, "PATCH", "/api/models/triage", {"description": "Tickets"}) == 200
    assert status(builder, "POST", "/api/catalog/sync") == 403
    assert status(builder, "PUT", "/api/settings/data", {"row_limit": 1000}) == 403


def test_base_models_need_an_admin_to_change_or_delete(harness: Harness, team: Team) -> None:
    add_base(harness)
    refused = team.builder.patch(f"/api/models/{BASE}", json={"description": "Mine"}, headers=csrf(team.builder))
    assert refused.status_code == 403 and refused.json()["detail"] == "This needs the Admin role"
    assert status(team.builder, "DELETE", f"/api/models/{BASE}") == 403
    assert status(team.viewer, "GET", f"/api/models/{BASE}") == 200
    assert status(team.admin, "PATCH", f"/api/models/{BASE}", {"description": "Shared"}) == 200


def test_admins_reach_everything(team: Team) -> None:
    admin = team.admin
    assert status(admin, "PUT", "/api/policies/request_bodies", {"value": False}) == 200
    assert status(admin, "GET", "/api/audit") == 200
    assert status(admin, "GET", "/api/system/install") == 200
    assert status(admin, "GET", "/api/accounts") == 200


def test_people_without_a_role_see_nothing(team: Team) -> None:
    nobody = team.nobody
    refused = nobody.get("/api/models")
    assert refused.status_code == 403 and "Ask an admin" in refused.json()["detail"]
    person = nobody.get("/api/auth/session").json()["person"]
    assert (person["email"], person["role"]) == ("nobody@example.com", None)
    assert status(nobody, "POST", "/api/auth/logout") == 204


def finish_with_mistakes(harness: Harness) -> None:
    finish(harness, "eval", accuracy=0.9)


def test_viewers_get_scores_without_data_rows(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish_with_mistakes(harness)
    people = team_of(harness)
    path = f"/api/models/{SLUG}/versions"
    assert [len(version["mistakes"]) for version in people.admin.get(path).json()] == [3, 0]
    assert [len(version["mistakes"]) for version in people.builder.get(path).json()] == [3, 0]
    seen = people.viewer.get(path).json()
    assert [version["mistakes"] for version in seen] == [[], []]
    assert seen[0]["score"] == 0.9
    job = next(item["id"] for item in people.admin.get("/api/jobs").json()["items"] if item["kind"] == "eval")
    assert people.admin.get(f"/api/jobs/{job}").json()["result"] is not None
    assert people.viewer.get(f"/api/jobs/{job}").json()["result"] is None
    detail = people.viewer.get(f"/api/models/{SLUG}").json()
    assert all(check["examples"] == [] for check in detail["dataset_version"]["checks"])


def test_fastapi_doc_paths_are_not_served(harness: Harness) -> None:
    harness.settings.web_dist.mkdir(parents=True, exist_ok=True)
    (harness.settings.web_dist / "index.html").write_text("<!doctype html>")
    anonymous = TestClient(harness.app)
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert anonymous.get(path).status_code == 404
        assert harness.client.get(path).status_code == 404
    assert anonymous.get("/developers").status_code == 200


def test_the_api_reference_needs_a_role(harness: Harness) -> None:
    people = team_of(harness)
    for path in ("/api/openapi/v1.json", "/api/openapi/api.json"):
        assert TestClient(harness.app).get(path).status_code == 401
        assert people.nobody.get(path).status_code == 403
        assert people.viewer.get(path).status_code == 200


def test_every_response_refuses_framing_and_sniffing(harness: Harness) -> None:
    harness.settings.web_dist.mkdir(parents=True, exist_ok=True)
    (harness.settings.web_dist / "index.html").write_text("<!doctype html>")
    anonymous = TestClient(harness.app)
    replies = (anonymous.get("/settings/accounts"), anonymous.get("/api/accounts"), harness.client.get("/api/models"))
    for reply in replies:
        assert reply.headers["x-frame-options"] == "DENY"
        policy = dict(part.strip().split(" ", 1) for part in reply.headers["content-security-policy"].split(";"))
        assert policy["frame-ancestors"] == "'none'"
        assert policy["script-src"] == "'self'" and policy["default-src"] == "'self'"
        assert policy["object-src"] == "'none'" and policy["base-uri"] == "'self'"
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert reply.headers["referrer-policy"] == "same-origin"
        assert "strict-transport-security" not in reply.headers
    secure = TestClient(harness.app, base_url="https://minibrain.example").get("/settings/accounts")
    assert secure.headers["strict-transport-security"] == "max-age=31536000"


RANKS = {"signed_in": 0, "viewer": 1, "builder": 2, "admin": 3}
OPEN_PATHS = {"/healthz", "/readyz", "/metrics", "/{path:path}"}
REFUSED = frozenset({401, 403})


def filled(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


@dataclass(frozen=True)
class Caller:
    name: str
    client: TestClient
    rank: int
    has_role: bool = True


def signed_in_as(harness: Harness, role: Role | None) -> TestClient:
    client = TestClient(harness.app, raise_server_exceptions=False)
    return sign_in(harness.app, client, f"{role.value if role is not None else 'nobody'}@example.com", role)


def callers_below_admin(harness: Harness) -> list[Caller]:
    return [
        Caller("no session", TestClient(harness.app, raise_server_exceptions=False), -1, has_role=False),
        Caller("no role", signed_in_as(harness, None), 0, has_role=False),
        Caller("viewer", signed_in_as(harness, Role.VIEWER), RANKS["viewer"]),
        Caller("builder", signed_in_as(harness, Role.BUILDER), RANKS["builder"]),
    ]


def below(caller: Caller, role: str) -> bool:
    if role == "public":
        return False
    needed = RANKS[role] if caller.has_role or role == "signed_in" else RANKS["viewer"]
    return caller.rank < needed


def refusals(callers: list[Caller], routes: dict[tuple[str, str], str]) -> list[tuple[str, str, str, int]]:
    let_through = []
    for (method, path), role in sorted(routes.items()):
        for caller in callers:
            if not below(caller, role):
                continue
            found = caller.client.request(method, filled(path), json={}).status_code
            if found not in REFUSED:
                let_through.append((caller.name, method, path, found))
    return let_through


def test_every_guarded_api_route_refuses_lower_roles(harness: Harness) -> None:
    callers = callers_below_admin(harness)
    routes = {route: role for route, role in ROUTE_ROLES.items() if route != ("POST", "/api/auth/logout")}
    assert refusals(callers, routes) == []
    checked = sum(below(caller, role) for role in routes.values() for caller in callers)
    assert checked > 600


def key_secret(client: TestClient, body: dict[str, Any]) -> tuple[int, str]:
    created = client.post("/api/keys", json=body)
    assert created.status_code == 201, created.text
    return created.json()["id"], created.json()["secret"]


def keyed(harness: Harness, secret: str) -> TestClient:
    return TestClient(harness.app, headers={"Authorization": f"Bearer {secret}"}, raise_server_exceptions=False)


def change_key(harness: Harness, key_id: int, **values: Any) -> None:
    with harness.sessions() as session:
        key = session.get(ApiKey, key_id)
        assert key is not None
        for name, value in values.items():
            setattr(key, name, value)
        session.commit()


def change_person(harness: Harness, email: str, **values: Any) -> None:
    with harness.sessions() as session:
        user = find_local(session, email)
        assert user is not None
        for name, value in values.items():
            setattr(user, name, value)
        session.commit()


def owned_key(harness: Harness, email: str, role: Role | None, body: dict[str, Any]) -> str:
    harness.person(Role.BUILDER, email)
    key_id, secret = key_secret(harness.client, body | {"all_models": True, "all_documents": True})
    with harness.sessions() as session:
        person = find_local(session, email)
        key = session.get(ApiKey, key_id)
        assert person is not None and key is not None
        key.created_by_id = person.id
        person.role = role.value if role is not None else None
        session.commit()
    return secret


def keys_without_access(harness: Harness) -> dict[str, TestClient]:
    everything = {"all_models": True, "all_documents": True}
    _, models_only = key_secret(harness.client, {"name": "models only"} | everything)
    expired_id, expired = key_secret(harness.client, {"name": "expired", "role": "builder"} | everything)
    change_key(harness, expired_id, expires_at=now() - timedelta(minutes=1))
    revoked_id, revoked = key_secret(harness.client, {"name": "revoked", "role": "builder"} | everything)
    assert harness.client.delete(f"/api/keys/{revoked_id}").status_code == 204
    orphaned = owned_key(harness, "leaver@example.com", Role.BUILDER, {"name": "orphaned", "role": "builder"})
    change_person(harness, "leaver@example.com", disabled=True)
    return {
        "a key for /v1 only": keyed(harness, models_only),
        "an expired key": keyed(harness, expired),
        "a revoked key": keyed(harness, revoked),
        "a key whose owner was turned off": keyed(harness, orphaned),
        "a made-up key": keyed(harness, KEY_PREFIX + "x" * 43),
    }


def test_every_api_route_refuses_a_key_without_access(harness: Harness) -> None:
    let_through = []
    for name, client in keys_without_access(harness).items():
        for method, path in sorted(ROUTE_ROLES):
            found = client.request(method, filled(path), json={}).status_code
            if found not in REFUSED:
                let_through.append((name, method, path, found))
    assert let_through == []


def test_a_key_never_reaches_past_its_own_role_or_its_owners(harness: Harness) -> None:
    everything = {"all_models": True, "all_documents": True}
    _, viewer_key = key_secret(harness.client, {"name": "viewer key", "role": "viewer"} | everything)
    demoted_key = owned_key(harness, "demoted@example.com", Role.VIEWER, {"name": "demoted", "role": "builder"})
    roleless_key = owned_key(harness, "roleless@example.com", None, {"name": "roleless", "role": "viewer"})
    callers = [
        Caller("a viewer key", keyed(harness, viewer_key), RANKS["viewer"]),
        Caller("a builder key of a viewer", keyed(harness, demoted_key), RANKS["viewer"]),
        Caller("a key of a person with no role", keyed(harness, roleless_key), 0, has_role=False),
    ]
    routes = {route: ROUTE_ROLES[route] for route in KEY_ROUTES}
    assert refusals(callers, routes) == []
    assert sum(below(caller, role) for role in routes.values() for caller in callers) > 20


UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def without_csrf(harness: Harness) -> dict[str, TestClient]:
    other = harness.person(Role.ADMIN, "other-admin@example.com")
    cookies = harness.client.cookies
    return {
        "no token": TestClient(harness.app, cookies=cookies),
        "an empty bearer": TestClient(harness.app, cookies=cookies, headers={"Authorization": "Bearer "}),
        "another session's token": TestClient(
            harness.app, cookies=cookies, headers={CSRF_HEADER: other.headers[CSRF_HEADER]}
        ),
        "a made-up token": TestClient(harness.app, cookies=cookies, headers={CSRF_HEADER: "x" * 43}),
        "the session cookie as the token": TestClient(
            harness.app, cookies=cookies, headers={CSRF_HEADER: cookies[SESSION_COOKIE]}
        ),
    }


def test_every_state_changing_api_route_needs_this_sessions_csrf_token(harness: Harness) -> None:
    blank_dataset(harness.client)
    before = harness.client.get("/api/datasets").json()
    let_through = []
    for name, client in without_csrf(harness).items():
        for (method, path), role in sorted(ROUTE_ROLES.items()):
            if method not in UNSAFE or role == "public":
                continue
            reply = client.request(method, filled(path), json={})
            if reply.status_code != 403 or reply.json()["detail"] != CSRF_MISSING:
                let_through.append((name, method, path, reply.status_code))
    assert let_through == []
    assert harness.client.get("/api/datasets").json() == before
    assert harness.client.get("/api/me").status_code == 200


def test_every_other_route_needs_its_token(harness: Harness) -> None:
    anonymous = TestClient(harness.app)
    signed_in = harness.client
    key = {"name": "mcp", "all_models": True, "role": "builder"}
    created = harness.client.post("/api/keys", json=key)
    assert created.status_code == 201, created.text
    keyed = TestClient(harness.app, headers={"Authorization": f"Bearer {created.json()['secret']}"})
    let_through = []
    for route in harness.app.routes:
        path = getattr(route, "path", "")
        if not isinstance(route, APIRoute) or path.startswith("/api/") or path in OPEN_PATHS:
            continue
        callers = (anonymous, signed_in) if path.startswith("/v1/") else (anonymous, signed_in, keyed)
        for method in sorted(route.methods or ()):
            for client in callers:
                if client.request(method, filled(path), json={}).status_code != 401:
                    let_through.append((method, path))
    assert let_through == []


def test_non_ascii_tokens_are_refused_not_crashed(harness: Harness) -> None:
    anonymous = TestClient(harness.app, raise_server_exceptions=False)
    for token in ("é", "engine.t1.rack.é"):
        bearer = {b"authorization": f"Bearer {token}".encode("latin-1")}
        for path in ("/internal/worker/bases", "/internal/gateway/bases"):
            assert anonymous.get(path, headers=bearer).status_code == 401, (token, path)
    signed_in = TestClient(harness.app, raise_server_exceptions=False, cookies=harness.client.cookies)
    refused = signed_in.post("/api/auth/logout", headers={b"x-csrf-token": "é".encode("latin-1")})
    assert refused.status_code == 403


def test_viewers_never_see_training_rows_in_a_checks_table(harness: Harness) -> None:
    create_model(harness)
    clashing = tickets_csv().decode() + "same words,billing\nsame words,bug\nsame words,billing\n"
    give_data(harness, SLUG, clashing.encode())
    build_dataset(harness)
    people = team_of(harness)
    shown = people.admin.get(f"/api/models/{SLUG}").json()["dataset_version"]["checks"]
    assert [check for check in shown if "same words" in json.dumps(check["table"])]
    seen = people.viewer.get(f"/api/models/{SLUG}").json()["dataset_version"]["checks"]
    assert "same words" not in json.dumps(seen)
    assert all((check["table"], check["columns"], check["examples"]) == ([], [], []) for check in seen)
