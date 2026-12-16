import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from minibrain.gateway.front_door import open_front_door

PATHS = (
    "/api/datasets/%1C",
    "/api/models/00%1A00/reference-runs/null",
    "/api/a%2Fb",
    "/api/x%7F?q=%01",
    "/api/%E2%9C%93",
)


def echoing() -> FastAPI:
    app = FastAPI()

    @app.api_route("/{path:path}", methods=["GET", "DELETE"])
    def echo(request: Request, path: str) -> dict[str, str]:
        return {"path": request.url.path, "raw": request.scope["raw_path"].decode(), "query": request.url.query}

    return app


@pytest.mark.parametrize("path", PATHS)
def test_the_front_door_passes_any_escaped_path_on_as_it_came(path: str) -> None:
    coordinator = echoing()
    front = FastAPI()
    open_front_door(front, "http://coordinator", "key", transport=httpx.ASGITransport(app=coordinator))
    for method in ("GET", "DELETE"):
        through = TestClient(front).request(method, path)
        direct = TestClient(coordinator).request(method, path)
        assert through.status_code == 200, through.text
        assert through.json() == direct.json()
