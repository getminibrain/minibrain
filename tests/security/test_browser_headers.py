from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from minibrain.api.sections import routes_of
from tests.conftest import Harness

PAGE = "<!doctype html><title>minibrain</title>"
RENDERED_TYPES = ("text/html", "application/xhtml+xml", "image/svg+xml", "text/xml", "application/xml")


def test_signed_in_answers_and_downloads_are_never_stored(harness: Harness) -> None:
    for path in ("/api/auth/session", "/api/models", "/api/audit/export", "/api/keys"):
        reply = harness.client.get(path)
        assert reply.status_code == 200, (path, reply.text)
        assert reply.headers["cache-control"] == "no-store", path
    assert TestClient(harness.app).get("/api/models").headers["cache-control"] == "no-store"


def test_gateway_answers_carry_the_same_headers_and_are_never_stored(harness: Harness) -> None:
    for reply in (TestClient(harness.gateway).get("/v1/models"), harness.client.get("/v1/models")):
        assert reply.headers["cache-control"] == "no-store"
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert reply.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]
        assert reply.headers["cross-origin-opener-policy"] == "same-origin"


def test_pages_and_answers_keep_other_windows_and_device_features_out(harness: Harness) -> None:
    harness.settings.web_dist.mkdir(parents=True, exist_ok=True)
    (harness.settings.web_dist / "index.html").write_text(PAGE)
    for reply in (TestClient(harness.app).get("/settings/accounts"), harness.client.get("/api/models")):
        assert reply.headers["cross-origin-opener-policy"] == "same-origin"
        features = dict(part.strip().split("=", 1) for part in reply.headers["permissions-policy"].split(","))
        assert {features[name] for name in ("camera", "microphone", "geolocation", "payment", "usb")} == {"()"}


def response_class_of(route: APIRoute) -> type:
    found: object = getattr(route.response_class, "value", route.response_class)
    return found if isinstance(found, type) else type(None)


def test_no_api_route_answers_with_a_page_the_browser_would_run(harness: Harness) -> None:
    routes = [route for route in routes_of(harness.app.routes) if isinstance(route, APIRoute)]
    pages = [route.path for route in routes if issubclass(response_class_of(route), HTMLResponse)]
    declared = [
        (path, kind)
        for path, item in harness.app.openapi()["paths"].items()
        for operation in item.values()
        for answer in operation.get("responses", {}).values()
        for kind in answer.get("content", {})
        if kind.startswith(RENDERED_TYPES)
    ]
    assert (pages, declared) == ([], [])
    assert len(routes) > 200
