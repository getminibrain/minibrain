import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from minibrain.base_models import base_model
from minibrain.ml.completion import Piece
from minibrain.serve import engines as engines_module
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend
from tests.conftest import GATEWAY_TOKEN

BASE = "qwen3-0.6b"
REQUEST = CompletionRequest(base_model(BASE), [{"role": "user", "content": "hi"}], None, 8)
HELD_SECONDS = 3.0


@contextmanager
def engine(first_line: bool) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            self.rfile.read(int(self.headers.get("content-length", "0")))
            if not first_line:
                time.sleep(HELD_SECONDS)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write((json.dumps({"piece": Piece(content="Hel").as_dict()}) + "\n").encode())
            self.wfile.flush()
            time.sleep(HELD_SECONDS)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def backend_for(url: str) -> EngineBackend:
    replica = {"url": url, "state": "ready", "pool": "local"}
    return EngineBackend(lambda: {BASE: [replica]}, GATEWAY_TOKEN)


def test_the_gateway_stops_sending_to_an_engine_slow_to_start_answering(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engines_module, "STALL_SECONDS", 1.0)
    with engine(first_line=False) as url:
        backend = backend_for(url)
        started = time.monotonic()
        with pytest.raises(EngineUnavailableError, match="did not start answering within 1 s"):
            list(backend.stream(REQUEST))
        assert time.monotonic() - started < HELD_SECONDS
        assert backend.balancer.state({"url": url, "state": "ready"}) == "down"


def test_the_gateway_ends_an_answer_that_stalls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engines_module, "STALL_SECONDS", 1.0)
    with engine(first_line=True) as url:
        backend = backend_for(url)
        events = backend.stream(REQUEST)
        first = next(events)
        assert isinstance(first, Piece) and first.content == "Hel"
        with pytest.raises(EngineUnavailableError, match="sent nothing for 1 s, so this gateway ended the answer"):
            next(events)
        assert backend.balancer.state({"url": url, "state": "ready"}) == "down"
