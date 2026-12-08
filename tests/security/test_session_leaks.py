import httpx
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from minibrain.gateway.front_door import open_front_door
from minibrain.providers.chat import Endpoint
from minibrain.providers.openai import OpenAIClient
from minibrain.upstream.forward import LocalForwarder
from tests.conftest import Harness

KEY = "front-door-key"
SET = httpx.Response(200, headers={"set-cookie": "session=someone-else; Path=/"})


def signing_coordinator() -> FastAPI:
    app = FastAPI()

    @app.post("/api/auth/login")
    def login(response: Response) -> dict[str, bool]:
        response.set_cookie("minibrain_session", "admin-session", httponly=True, samesite="lax")
        return {"signed_in": True}

    @app.get("/api/auth/session")
    def session(request: Request) -> dict[str, str | None]:
        return {"cookie": request.headers.get("cookie")}

    return app


def test_the_front_door_never_hands_one_visitors_session_to_another() -> None:
    app = FastAPI()
    open_front_door(app, "http://coordinator", KEY, transport=httpx.ASGITransport(app=signing_coordinator()))
    signed_in = TestClient(app)
    assert signed_in.post("/api/auth/login").json() == {"signed_in": True}
    assert signed_in.get("/api/auth/session").json() == {"cookie": "minibrain_session=admin-session"}
    assert TestClient(app).get("/api/auth/session").json() == {"cookie": None}


def kept(client: httpx.Client, url: str) -> int:
    SET.request = httpx.Request("GET", url)
    client.cookies.extract_cookies(SET)
    return len(client.cookies)


def test_clients_shared_by_every_caller_keep_no_cookies_from_upstreams(harness: Harness) -> None:
    provider = OpenAIClient(Endpoint("openai", "https://api.openai.com/v1", "gpt", "sk-test"))
    forwarder = LocalForwarder(harness.sessions, harness.settings)
    assert kept(provider.http, "https://api.openai.com/v1/chat/completions") == 0
    assert kept(forwarder.http, "https://upstream.example.com/v1/chat/completions") == 0
