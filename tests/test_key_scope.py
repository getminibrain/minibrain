import re
from typing import Any

from fastapi.testclient import TestClient

from minibrain.api.key_reach import ALL_MODELS_ACTIONS, KEY_ROUTES, NOT_FOR_KEYS, Reach, all_models_needed
from minibrain.api.sections import routes_of
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_answer import BANDS, MODEL, indexed
from tests.test_mcp import answer, bearer, call, dataset_slug, text_of
from tests.test_retrieval import SLUG

PARAMETER = re.compile(r"\{([^}:]+)(:[^}]+)?\}")


def scoped_key(harness: Harness, *slugs: str, groups: list[str] | None = None, role: str = "builder") -> str:
    body = {
        "name": f"agent-{'-'.join(slugs)}-{len(groups or [])}",
        "models": [{"kind": "custom", "key": slug} for slug in slugs],
        "access_groups": groups or [],
        "role": role,
    }
    created = harness.client.post("/api/keys", json=body)
    assert created.status_code == 201, created.text
    return created.json()["secret"]


def model_on(harness: Harness, name: str, dataset: str) -> str:
    created = harness.client.post("/api/models", json={"name": name, "dataset": dataset})
    assert created.status_code == 201, created.text
    return created.json()["slug"]


def test_a_key_reaches_only_its_own_models_on_the_api(harness: Harness) -> None:
    dataset = dataset_slug(harness)
    mine = model_on(harness, "Triage", dataset)
    other = model_on(harness, "Routing", dataset)
    secret = scoped_key(harness, mine)
    client = TestClient(harness.app, headers=bearer(secret))
    assert [row["key"] for row in client.get("/api/models").json()] == [mine]
    assert client.get(f"/api/models/{mine}").status_code == 200
    for method, path in (
        ("GET", f"/api/models/{other}"),
        ("GET", f"/api/models/{other}/versions"),
        ("POST", f"/api/models/{other}/rescore"),
        ("GET", f"/api/models/{other}/model.yaml"),
    ):
        refused = client.request(method, path)
        assert refused.status_code == 403, (method, path)
        assert refused.json()["detail"] == f"This API key does not cover {other}"
    jobs = client.get("/api/jobs").json()["items"]
    assert jobs and {job["model"] for job in jobs} == {mine}
    everyone = harness.client.get("/api/jobs").json()["items"]
    hidden = next(job["id"] for job in everyone if job["model"] == other)
    assert client.get(f"/api/jobs/{hidden}").json() == {"detail": f"No job {hidden}"}
    assert client.get(f"/api/jobs/{hidden}").status_code == 404
    for method, path, template, body in (
        ("POST", "/api/models", "/api/models", {"name": "Third", "dataset": dataset}),
        ("GET", "/api/datasets", "/api/datasets", None),
        ("PUT", f"/api/models/{mine}/file", "/api/models/{name}/file", {}),
    ):
        refused = client.request(method, path, json=body)
        detail = all_models_needed(method, template)
        assert (refused.status_code, refused.json()["detail"]) == (403, detail), (method, path)
    creating = client.post("/api/models", json={"name": "Fourth"}).json()["detail"]
    needs = "Creating a model needs an API key for all models; a Builder or Admin creates one under API keys."
    assert creating == needs


def other_models_path(path: str, other: str, job: int) -> str:
    values = {"name": other, "number": "0", "job_id": str(job)}
    return PARAMETER.sub(lambda found: values[found.group(1)], path)


def test_a_key_for_one_model_is_refused_on_every_route_of_another(harness: Harness) -> None:
    dataset = dataset_slug(harness)
    mine = model_on(harness, "Triage", dataset)
    other = model_on(harness, "Routing", dataset)
    jobs = harness.client.get("/api/jobs").json()["items"]
    hidden = next(job["id"] for job in jobs if job["model"] == other)
    client = TestClient(harness.app, headers=bearer(scoped_key(harness, mine)), raise_server_exceptions=False)
    expected = {
        Reach.MODEL: (403, f"This API key does not cover {other}"),
        Reach.ROWS: (403, f"This API key does not cover {other}"),
        Reach.JOB: (404, f"No job {hidden}"),
    }
    let_through = []
    for (method, path), reach in sorted(KEY_ROUTES.items()):
        wanted = (403, all_models_needed(method, path)) if reach is Reach.ALL_MODELS else expected.get(reach)
        if wanted is None:
            continue
        found = client.request(method, other_models_path(path, other, hidden), json={})
        if (found.status_code, found.json().get("detail")) != wanted:
            let_through.append((method, path, found.status_code))
    assert let_through == []
    assert other not in {row["key"] for row in client.get("/api/models").json()}
    assert other not in {job["model"] for job in client.get("/api/jobs").json()["items"]}
    body = {"model": f"{other}@0", "messages": [{"role": "user", "content": "hello"}]}
    refused = client.post("/api/playground/chat/completions", json=body)
    assert (refused.status_code, refused.json()["detail"]) == (403, f"This API key does not cover {other}@0")
    assert {reach for reach in KEY_ROUTES.values()} == {Reach.OPEN, Reach.NARROWED, Reach.ALL_MODELS, *expected}
    assert {route for route, reach in KEY_ROUTES.items() if reach is Reach.ALL_MODELS} == set(ALL_MODELS_ACTIONS)


def test_mcp_tools_see_only_the_keys_models(harness: Harness) -> None:
    dataset = dataset_slug(harness)
    mine = model_on(harness, "Triage", dataset)
    other = model_on(harness, "Routing", dataset)
    secret = scoped_key(harness, mine)
    assert [row["model"] for row in answer(harness, secret, "list_models")] == [mine]
    refused = call(harness, secret, "get_model", {"model": other})
    assert refused.is_error and text_of(refused) == f"403: This API key does not cover {other}"
    jobs = answer(harness, secret, "list_jobs")["jobs"]
    assert {job["model"] for job in jobs} == {mine}
    theirs = next(job["id"] for job in harness.client.get("/api/jobs").json()["items"] if job["model"] == other)
    refused = call(harness, secret, "pause_job", {"job": theirs})
    assert refused.is_error and text_of(refused) == f"404: No job {theirs}"
    refused = call(harness, secret, "add_model", {"name": "Third", "dataset": dataset})
    assert refused.is_error and text_of(refused) == f"403: {all_models_needed('POST', '/api/models')}"


def test_a_key_reads_only_its_own_documents_on_the_api(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    plain = TestClient(harness.app, headers=bearer(scoped_key(harness, SLUG)))
    refused = plain.post(f"/api/models/{SLUG}/index/search", json={"query": BANDS})
    assert (refused.status_code, refused.json()["detail"]) == (403, NOT_FOR_KEYS)
    assert plain.get(f"/api/models/{SLUG}/index/documents").status_code == 403
    body = {"model": MODEL, "messages": [{"role": "user", "content": BANDS}]}
    titles = {item["title"] for item in plain.post("/api/playground/chat/completions", json=body).json()["citations"]}
    assert titles and "Salary bands" not in titles
    hidden = plain.get(f"/api/models/{SLUG}/versions/0/answers")
    assert hidden.status_code == 403 and "cannot read every document" in hidden.json()["detail"]
    scored = next(job["id"] for job in harness.client.get("/api/jobs").json()["items"] if job["kind"] == "eval")
    assert harness.client.get(f"/api/jobs/{scored}").json()["result"] is not None
    assert plain.get(f"/api/jobs/{scored}").json()["result"] is None
    hr = TestClient(harness.app, headers=bearer(scoped_key(harness, SLUG, groups=["hr"])))
    cited = hr.post("/api/playground/chat/completions", json=body).json()["citations"]
    assert cited[0]["title"] == "Salary bands"
    assert hr.get(f"/api/models/{SLUG}/versions/0/answers").status_code == 200
    assert hr.get(f"/api/jobs/{scored}").json()["result"] is not None


def test_the_playground_refuses_a_model_outside_the_key(harness: Harness, embedder: FakeEmbedder) -> None:
    indexed(harness)
    elsewhere = model_on(harness, "Elsewhere", dataset_slug(harness))
    client = TestClient(harness.app, headers=bearer(scoped_key(harness, elsewhere)))
    body = {"model": MODEL, "messages": [{"role": "user", "content": BANDS}]}
    refused = client.post("/api/playground/chat/completions", json=body)
    assert (refused.status_code, refused.json()["detail"]) == (403, f"This API key does not cover {MODEL}")


def filled(path: str) -> str:
    return PARAMETER.sub("1", path)


def api_routes(harness: Harness) -> list[tuple[str, str]]:
    found = []
    for route in routes_of(harness.app.routes):
        if route.path.startswith("/api/"):
            found += [(method, route.path) for method in sorted(route.methods or ()) if method != "HEAD"]
    return found


def test_every_other_api_route_is_closed_to_keys(harness: Harness) -> None:
    routes = api_routes(harness)
    assert set(KEY_ROUTES) <= set(routes)
    body = {"name": "everything", "all_models": True, "all_documents": True, "role": "builder"}
    secret = harness.client.post("/api/keys", json=body).json()["secret"]
    client = TestClient(harness.app, headers=bearer(secret))
    opened: list[Any] = []
    for method, path in routes:
        if (method, path) in KEY_ROUTES:
            continue
        found = client.request(method, filled(path), json={})
        if found.status_code != 403 or found.json().get("detail") != NOT_FOR_KEYS:
            opened.append((method, path, found.status_code))
    assert opened == []
    assert len(routes) - len(KEY_ROUTES) > 250
