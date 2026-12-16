import ast
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from re import escape
from typing import ClassVar

import pytest
from sqlalchemy import select

from minibrain.models.catalog import sync_params
from minibrain.models.connectivity import Connectivity
from minibrain.models.download import TIMEOUT
from minibrain.models.hubadd import lookup
from minibrain.models.registry import download_params, repair_params
from minibrain.models.sources import HUB, HubSource
from minibrain.models.sync import fetched
from minibrain.outbound import OutboundRefusedError, outbound_client, rule_of
from minibrain.policy import Policy
from minibrain.registry.models import BaseModel, CatalogVariant
from tests.conftest import Harness

PORTS = range(18410, 18500)
ROOT = Path(__file__).resolve().parents[2] / "minibrain"
FACTORY = "outbound.py"
CALLS = {"Client", "AsyncClient", "get", "post", "put", "patch", "delete", "head", "options", "request", "stream"}
OTHER_CLIENTS = {
    ("worker.py", "__init__"): "worker to its own coordinator, an address the operator gave",
    ("check.py", "answers"): "minibrain check probes the addresses it was given on the command line",
    ("product_feedback.py", "post"): "Send feedback: the caller checks the policy first (reach), no redirects",
    ("cli.py", "answers"): "minibrain serve waits for its own front door on this machine",
    ("cli.py", "credentials"): "minibrain worker asks to join the coordinator address the operator gave",
    ("cli.py", "run_file"): "minibrain run to the coordinator address the operator gave",
    ("pinned_http.py", "pinned_client"): "HTTPS JSON sources: checked against the policy and pinned per connection",
    ("encryption/vault_transit.py", "__init__"): "Vault, configured by an Admin, not governed by the Network policy",
    ("providers/chat.py", "__init__"): "reference model providers: the address passes the policy when resolved",
    ("mcp/stdio.py", "serve"): "the MCP bridge to the coordinator address the user gave",
    ("mcp/http.py", "__call__"): "MCP over HTTP to this install's own API",
    ("models/copies.py", "bucket_client"): "presigned bucket links the coordinator signed; no redirects",
    ("serve/openai_server.py", "__init__"): "the engine to its own vLLM socket or SGLang port on this machine",
    ("serve/engine.py", "create_engine_app"): "the engine to its coordinator",
    ("telemetry/usage.py", "post"): "usage statistics: the caller checks the policy first, no redirects",
    ("serve/engine_socket.py", "engine_socket_app"): "the engine socket relay on this machine",
    ("serve/engine_socket.py", "engine_client"): "the engine socket on this machine",
    ("serve/tls.py", "__init__"): "gateway to engines with the install's engine certificates",
    ("serve/tls.py", "follow"): "gateway to engines with the install's engine certificates",
    ("serve/tls.py", "for_pool"): "gateway to another pool's engines, resolver-pinned, certificate names checked",
    ("data/extensions.py", "download"): "a CLI command an operator runs by hand to fetch DuckDB extensions",
    ("upgrade.py", "download"): "minibrain upgrade and version, run by hand: installer and release notes, never offline",
    ("gateway/front_door.py", "open_front_door"): "the front door to its own coordinator on this machine",
    ("gateway/relay.py", "__init__"): "gateway to engines it routes to",
    ("gateway/standalone.py", "create_gateway_app"): "gateway to its coordinator",
    ("upstream/forward.py", "__init__"): "upstream routes: the address passes the policy when resolved, no redirects",
    ("auth/oidc.py", "fetch"): "the identity provider an Admin configured",
}


class Hub(BaseHTTPRequestHandler):
    target = ""

    def do_GET(self) -> None:
        self.send_response(302)
        self.send_header("Location", f"{self.target}{self.path}")
        self.end_headers()

    do_HEAD = do_GET

    def log_message(self, format: str, *args: object) -> None:
        return


class Elsewhere(BaseHTTPRequestHandler):
    reached: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        Elsewhere.reached.append(self.path)
        body = b'{"snapshot": "x", "entries": []}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def served(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    for port in PORTS:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
    raise RuntimeError("no free port in 18410-18499")


@contextmanager
def redirecting() -> Iterator[tuple[str, str]]:
    elsewhere = served(Elsewhere)
    target = f"http://127.0.0.1:{elsewhere.server_port}"
    hub = served(type("RedirectingHub", (Hub,), {"target": target}))
    Elsewhere.reached = []
    try:
        yield f"http://localhost:{hub.server_port}", target
    finally:
        hub.shutdown()
        elsewhere.shutdown()


ALLOW_HUB_ONLY = Policy({"network": "allowlist", "allowed_hosts": ["localhost"]})
ALLOW_BOTH = Policy({"network": "allowlist", "allowed_hosts": ["localhost", "127.0.0.1"]})


def test_a_download_never_follows_a_redirect_to_a_host_off_the_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    with redirecting() as (endpoint, _):
        monkeypatch.setenv("MINIBRAIN_HF_ENDPOINT", endpoint)
        with (
            outbound_client(ALLOW_HUB_ONLY, timeout=TIMEOUT, follow_redirects=True) as client,
            pytest.raises(OutboundRefusedError, match=escape("add 127.0.0.1 to Allowed hosts")),
            HubSource("org/repo", "a" * 40, [], client).opened("config.json", 0),
        ):
            pass
        assert Elsewhere.reached == []
        with (
            outbound_client(ALLOW_BOTH, timeout=TIMEOUT, follow_redirects=True) as client,
            HubSource("org/repo", "a" * 40, [], client).opened("config.json", 0) as (_, chunks),
        ):
            assert b"".join(chunks).startswith(b"{")
        assert len(Elsewhere.reached) == 1


def test_the_catalogue_sync_hub_look_up_and_probe_obey_every_hop(monkeypatch: pytest.MonkeyPatch) -> None:
    with redirecting() as (endpoint, _):
        monkeypatch.setenv("MINIBRAIN_HF_ENDPOINT", endpoint)
        monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
        with pytest.raises(OutboundRefusedError, match=escape("127.0.0.1")):
            fetched(f"{endpoint}/catalog.json", ALLOW_HUB_ONLY)
        with pytest.raises(OutboundRefusedError, match=escape("127.0.0.1")):
            lookup("org/repo", ALLOW_HUB_ONLY)
        assert Connectivity().check(ALLOW_HUB_ONLY) is False
        assert Elsewhere.reached == []
        assert fetched(f"{endpoint}/catalog.json", ALLOW_BOTH) == {"snapshot": "x", "entries": []}


def test_the_policy_in_force_is_read_again_at_every_hop(monkeypatch: pytest.MonkeyPatch) -> None:
    read: list[Policy] = []

    def policy() -> Policy:
        read.append(ALLOW_BOTH if not read else ALLOW_HUB_ONLY)
        return read[-1]

    with redirecting() as (endpoint, _), pytest.raises(OutboundRefusedError, match=escape("127.0.0.1")):
        fetched(f"{endpoint}/catalog.json", policy)
    assert len(read) == 2 and Elsewhere.reached == []


def test_a_job_without_a_rule_reaches_nothing() -> None:
    with outbound_client(rule_of(None)) as client, pytest.raises(OutboundRefusedError, match="Offline"):
        client.get("http://127.0.0.1:18409/")


def test_download_repair_and_sync_jobs_carry_the_policy_in_force(harness: Harness) -> None:
    harness.client.put("/api/policies/network", json={"value": "allowlist"}).raise_for_status()
    harness.client.put("/api/policies/allowed_hosts", json={"value": ["huggingface.co"]}).raise_for_status()
    wanted = {"network": "allowlist", "allowed_hosts": ["huggingface.co"]}
    with harness.sessions() as session:
        variant = session.scalars(select(CatalogVariant)).first()
        assert variant is not None
        model = BaseModel(id="tiny", source="download", name="tiny", status="", files=[])
        assert download_params(session, harness.settings, model, variant, False)["network"] == wanted
        assert repair_params(session, harness.settings, model, HUB)["network"] == wanted
        assert sync_params(session)["network"] == wanted


def outbound_calls() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for path in sorted(ROOT.rglob("*.py")):
        relative = path.relative_to(ROOT).as_posix()
        if relative == FACTORY:
            continue
        tree = ast.parse(path.read_text())
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(function):
                func = node.func if isinstance(node, ast.Call) else None
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id in ("httpx", "httpx2")
                    and func.attr in CALLS
                ):
                    found.add((relative, function.name))
    return found


def test_outbound_http_clients_come_from_the_factory_or_are_listed_with_a_reason() -> None:
    found = outbound_calls()
    assert sorted(found - OTHER_CLIENTS.keys()) == []
    assert sorted(OTHER_CLIENTS.keys() - found) == []
