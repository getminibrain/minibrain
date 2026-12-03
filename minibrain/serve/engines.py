import json
import logging
import os
import platform
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from contextvars import ContextVar
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol

import httpx

from minibrain.auth.engine_calls import call_headers
from minibrain.base_models import BaseModelSpec
from minibrain.gateway.balance import Balancer, sticky_key
from minibrain.ml.completion import Completion, Piece
from minibrain.models.gpus import Grant, NoGpuError
from minibrain.models.hardware import LOCAL_POOL
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError, Event, OutputFormatError
from minibrain.serve.engine_output import LOG_FOLDER, FailureReport, Reporter, engine_runs, exits_of
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.serve.tls import EngineTrust, TrustedClient, untrusted_reason
from minibrain.settings import Settings
from minibrain.supervise import Supervisor
from minibrain.telemetry.trace import forwarded
from minibrain.worker import HttpClient

GENERATE_TIMEOUT = httpx.Timeout(300.0, connect=5.0)
PROBE_TIMEOUT = httpx.Timeout(1.0)
STARTUP_SECONDS = 600.0
START_RETRY_SECONDS = 10
START_WAIT: ContextVar[float | None] = ContextVar("engine_start_wait", default=None)
UNREACHABLE_SECONDS = 30.0
UNREACHED = (httpx.ConnectError, httpx.ConnectTimeout, OSError)
FETCH_WAIT_SECONDS = 60.0
FETCHING = "fetching"
IDLE_SECONDS = 900.0
PROBE_SECONDS = 5.0
FAILED_STATUS = 500

log = logging.getLogger("minibrain.engines")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class EngineGpus(Protocol):
    def grant(self, key: str) -> Grant | None: ...

    def release(self, key: str) -> None: ...


class EngineManager:
    def __init__(
        self,
        settings: Settings,
        main_url: str,
        idle_seconds: float = IDLE_SECONDS,
        hub_allowed: Callable[[], bool] = lambda: True,
        gpus: EngineGpus | None = None,
        failed: Reporter | None = None,
    ) -> None:
        self.settings = settings
        self.main_url = main_url
        self.idle_seconds = idle_seconds
        self.hub_allowed = hub_allowed
        self.gpus = gpus
        self.failed = failed
        self.engines: dict[str, tuple[str, Supervisor]] = {}
        self.used: dict[str, float] = {}
        self.waits: dict[str, str] = {}
        self.lock = threading.Lock()

    def start(self, spec: BaseModelSpec) -> str:
        grant = self.gpus.grant(spec.key) if self.gpus is not None else None
        port = free_port()
        command = [
            sys.executable,
            "-m",
            "minibrain.cli",
            "engine",
            "--spec",
            json.dumps(spec.as_dict()),
            "--port",
            str(port),
            "--main-url",
            self.main_url,
            "--parent",
            str(os.getpid()),
        ]
        env = os.environ | {"MINIBRAIN_GATEWAY_TOKEN": self.settings.secret("gateway_token")}
        if not self.hub_allowed():
            env |= {"HF_HUB_OFFLINE": "1"}
        if grant is not None:
            env |= grant.engine_env(os.environ)
        url = f"http://127.0.0.1:{port}"
        exits = exits_of(spec.key, LOCAL_POOL, platform.node() or "localhost", url, self.report)
        supervisor = Supervisor(f"engine {spec.key}", command, env, runs=engine_runs(self.logs(), exits))
        supervisor.start()
        self.engines[spec.key] = (url, supervisor)
        self.used[spec.key] = time.monotonic()
        self.waits.pop(spec.key, None)
        return url

    def logs(self) -> Path:
        return self.settings.home / LOG_FOLDER

    def report(self, failure: FailureReport) -> None:
        if self.failed is not None:
            self.failed(failure)

    def start_or_wait(self, spec: BaseModelSpec) -> None:
        try:
            self.start(spec)
        except NoGpuError as error:
            if self.waits.get(spec.key) != str(error):
                log.warning("%s", error)
            self.waits[spec.key] = str(error)

    def stopped(self, key: str, supervisor: Supervisor) -> None:
        supervisor.shutdown()
        if self.gpus is not None:
            self.gpus.release(key)

    def ensure(
        self,
        specs: dict[str, BaseModelSpec],
        registered: dict[str, list[dict[str, str]]],
        releasing: frozenset[str] = frozenset(),
    ) -> dict[str, str]:
        with self.lock:
            own = {key: url for key, (url, _) in self.engines.items()}
            elsewhere = {
                key for key, entries in registered.items() if any(entry["url"] != own.get(key) for entry in entries)
            }
            for key, spec in specs.items():
                if key not in self.engines and key not in elsewhere:
                    self.start_or_wait(spec)
            self.reap({key for key in specs if key not in elsewhere}, releasing)
            return {key: url for key, (url, _) in self.engines.items()}

    def reap(self, keep: set[str], releasing: frozenset[str] = frozenset()) -> None:
        moment = time.monotonic()
        for key in [key for key in self.engines if key not in keep]:
            if key in releasing or moment - self.used.get(key, 0.0) > self.idle_seconds:
                _, supervisor = self.engines.pop(key)
                log.info("stopping the engine for %s", key)
                self.stopped(key, supervisor)

    def ensure_one(self, spec: BaseModelSpec) -> str:
        with self.lock:
            found = self.engines.get(spec.key)
            if found:
                return found[0]
            try:
                return self.start(spec)
            except NoGpuError as error:
                raise EngineUnavailableError(str(error)) from error

    def touch(self, key: str) -> None:
        self.used[key] = time.monotonic()

    def stop_one(self, key: str) -> None:
        with self.lock:
            found = self.engines.pop(key, None)
        if found is not None:
            self.stopped(key, found[1])

    def url(self, base: str) -> str | None:
        found = self.engines.get(base)
        return found[0] if found else None

    def health(self, key: str, http: HttpClient) -> str | None:
        found = self.engines.get(key)
        if found is None:
            return None
        url, supervisor = found
        headers = call_headers(self.settings.secret("gateway_token"), LOCAL_POOL)
        try:
            response = http.request("GET", f"{url}/health", headers=headers)
        except (httpx.TransportError, OSError):
            response = None
        if response is not None and response.status_code == 200:
            return "running"
        if response is not None and fetching(response) is not None:
            return FETCHING
        failed = response is not None and response.status_code == FAILED_STATUS
        restarting = response is None and supervisor.restarts > 0
        return "unhealthy" if failed or restarting else "starting"

    def stop(self) -> None:
        for key, (_, supervisor) in list(self.engines.items()):
            self.stopped(key, supervisor)


Engines = Callable[[], dict[str, list[dict[str, str]]]]
Placements = Callable[[], dict[str, dict[str, int]]]
Trust = Callable[[], dict[str, Any]]
DRAIN_TIMEOUT = httpx.Timeout(10.0, connect=3.0)


def pool_of(entry: dict[str, str]) -> str:
    return entry.get("pool", LOCAL_POOL)


def in_pool(entry: dict[str, str], pool: str) -> bool:
    return pool_of(entry) == pool


def nothing_serves(base: str, pool: str | None) -> str:
    if pool is None or pool == LOCAL_POOL:
        return f"no engine serves {base}"
    return f"no engine serves {base} in pool {pool} yet; it starts on a machine in that pool"


def where_of(replicas: list[dict[str, str]]) -> str:
    pools = sorted({pool_of(entry) for entry in replicas})
    return f"pool {pools[0]}" if len(pools) == 1 else f"pools {', '.join(pools)}"


def unreachable(base: str, replicas: list[dict[str, str]], unreached: set[str]) -> str | None:
    if not replicas or any(entry.get("state") != "ready" or entry["url"] not in unreached for entry in replicas):
        return None
    urls = ", ".join(sorted(entry["url"] for entry in replicas))
    return (
        f"the engine for {base} in {where_of(replicas)} reports ready but this gateway cannot reach it at {urls}; "
        "check the address the engine advertises and any firewall between them"
    )


def plain_refused(base: str, replicas: list[dict[str, str]]) -> str:
    urls = ", ".join(sorted(entry["url"] for entry in replicas))
    return (
        f"the engine for {base} in {where_of(replicas)} serves plain HTTP at {urls} while engine TLS is on; it "
        "restarts with TLS when it next hears from main"
    )


def distrusted(base: str, replicas: list[dict[str, str]], refused: dict[str, str]) -> str | None:
    if not replicas or any(entry["url"] not in refused for entry in replicas):
        return None
    reasons = "; ".join(f"{url}: {refused[url]}" for url in sorted({entry["url"] for entry in replicas}))
    return (
        f"the engine for {base} in {where_of(replicas)} failed this gateway's TLS check ({reasons}); its certificate "
        "is not one main issued for that address, or main revoked it"
    )


def starting(base: str, waiting: str | None) -> EngineUnavailableError:
    message = waiting or f"the engine for {base} is starting; try again in {START_RETRY_SECONDS} s"
    return EngineUnavailableError(message, START_RETRY_SECONDS)


def drain_engine(
    http: HttpClient, url: str, headers: dict[str, str], routes: list[str], adapters: list[str]
) -> dict[str, Any]:
    response = http.request("POST", f"{url}/drain", json={"routes": routes, "adapters": adapters}, headers=headers)
    response.raise_for_status()
    return dict(response.json())


def fetching(response: Any) -> str | None:
    if response.status_code != 503:
        return None
    try:
        detail = response.json().get("detail")
    except ValueError:
        return None
    if isinstance(detail, dict) and detail.get("state") == FETCHING:
        return str(detail.get("message") or FETCHING)
    return None


def engine_detail(response: Any) -> str:
    try:
        return str(response.json().get("detail") or response.text)
    except ValueError:
        return response.text


def failed(response: Any) -> None:
    if response.status_code in (FAILED_STATUS, 409, 401):
        raise EngineUnavailableError(engine_detail(response))
    if response.status_code == 400:
        raise refusal(response)
    response.raise_for_status()


def refusal(response: Any) -> Exception:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict) and detail.get("code") == "unsupported_parameter":
        return UnsupportedParameterError(str(detail.get("param")), str(detail.get("message")))
    return OutputFormatError(engine_detail(response))


class EngineBackend:
    def __init__(
        self,
        engines: Engines,
        gateway_token: str,
        http: HttpClient | None = None,
        balancer: Balancer | None = None,
        trust: Trust = dict,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.engines = engines
        self.clock = clock
        self.sleep = sleep
        self.gateway_token = gateway_token
        self.trust_source = trust
        self.trust = EngineTrust()
        self.calls = TrustedClient(GENERATE_TIMEOUT)
        self.checks = TrustedClient(PROBE_TIMEOUT)
        self.http: HttpClient = http or self.calls.client
        self.probe: HttpClient = self.checks.client
        self.balancer = balancer or Balancer()

    def refresh(self) -> EngineTrust:
        trust = EngineTrust.from_dict(self.trust_source())
        if self.http is self.calls.client:
            self.http = self.calls.follow(trust)
        if self.probe is self.checks.client:
            self.probe = self.checks.follow(trust)
        self.trust = trust
        return trust

    def replicas(self, base: str, pool: str | None = None) -> list[dict[str, str]]:
        found = self.engines().get(base, [])
        return found if pool is None else [entry for entry in found if in_pool(entry, pool)]

    def usable(self, base: str, pool: str | None, trust: EngineTrust) -> list[dict[str, str]]:
        found = self.replicas(base, pool)
        if not found:
            raise EngineUnavailableError(nothing_serves(base, pool))
        allowed = [entry for entry in found if not trust.refuses(entry["url"])]
        if not allowed:
            raise EngineUnavailableError(plain_refused(base, found))
        return allowed

    def headers_for(self, pool: str) -> dict[str, str]:
        return call_headers(self.gateway_token, pool)

    def body_of(self, request: CompletionRequest) -> dict[str, Any]:
        adapter = (
            {"name": request.adapter.name, "artifact": request.adapter.artifact, "base_hash": request.adapter.base_hash}
            if request.adapter
            else None
        )
        body = {
            "messages": request.messages,
            "adapter": adapter,
            "max_tokens": request.max_tokens,
            "route": request.route,
            "sampling": request.sampling.given(),
            "tools": list(request.tools.tools),
            "tool_choice": request.tools.choice,
            "parallel_tool_calls": request.tools.parallel,
            "reasoning": request.reasoning,
            "template_extra": request.template_extra,
        }
        if request.prompt is not None:
            body["prompt"] = request.prompt
        if request.constraint is not None:
            body["constraint"] = asdict(request.constraint)
        return body

    def send(self, url: str, pool: str, body: dict[str, Any], stream: bool) -> tuple[Any, ExitStack]:
        stack = ExitStack()
        headers = self.headers_for(pool) | forwarded()
        if not stream:
            return self.http.request("POST", f"{url}/generate", json=body, headers=headers), stack
        try:
            streamed = self.http.stream("POST", f"{url}/generate", json=body | {"stream": True}, headers=headers)
            response = stack.enter_context(streamed)
            if response.status_code != 200:
                response.read()
        except BaseException:
            stack.close()
            raise
        return response, stack

    def opened(self, request: CompletionRequest, stream: bool) -> tuple[Any, ExitStack]:
        base = request.base.key
        trust = self.refresh()
        body = self.body_of(request)
        history = request.messages or [{"role": "user", "content": request.prompt or ""}]
        key = sticky_key(base, request.adapter.name if request.adapter else None, history)
        started = self.clock()
        deadline = started + STARTUP_SECONDS
        patience = START_WAIT.get()
        tried: set[str] = set()
        unreached: set[str] = set()
        refused: dict[str, str] = {}
        waiting: str | None = None
        while True:
            replicas = self.usable(base, request.pool, trust)
            url = self.balancer.choose(replicas, key, tried)
            if url is None:
                untrusted = distrusted(base, replicas, refused)
                if untrusted is not None:
                    raise EngineUnavailableError(untrusted)
                if waiting is not None and self.clock() - started > FETCH_WAIT_SECONDS:
                    raise EngineUnavailableError(waiting)
                stranded = unreachable(base, replicas, unreached)
                if stranded is not None and self.clock() - started > UNREACHABLE_SECONDS:
                    raise EngineUnavailableError(stranded)
                if self.clock() > deadline:
                    raise EngineUnavailableError(f"no engine for {base} is reachable")
                if patience is not None and stranded is None and self.clock() - started > patience:
                    raise starting(base, waiting)
                self.sleep(1.0)
                tried.clear()
                waiting = None
                continue
            pool = next(pool_of(entry) for entry in replicas if entry["url"] == url)
            try:
                response, stack = self.send(url, pool, body, stream)
            except (httpx.TransportError, OSError) as error:
                self.balancer.release(url)
                self.balancer.mark(url, "down")
                tried.add(url)
                reason = untrusted_reason(error)
                if reason is not None:
                    refused[url] = reason
                elif isinstance(error, UNREACHED):
                    unreached.add(url)
                continue
            unreached.discard(url)
            stack.callback(self.balancer.release, url)
            if response.status_code == 503:
                stack.close()
                self.balancer.mark(url, "loading")
                tried.add(url)
                waiting = fetching(response)
                if waiting is not None:
                    deadline = self.clock() + STARTUP_SECONDS
                continue
            if response.status_code != 200:
                stack.close()
                failed(response)
            self.balancer.mark(url, "ready")
            if tried:
                self.balancer.rebind(key, url)
            return response, stack

    def complete(self, request: CompletionRequest) -> Completion:
        response, stack = self.opened(request, False)
        with stack:
            return Completion.from_dict(response.json())

    def stream(self, request: CompletionRequest) -> Iterator[Event]:
        response, stack = self.opened(request, True)
        with stack:
            for line in response.iter_lines():
                if not line.strip():
                    continue
                found = json.loads(line)
                if "error" in found:
                    raise EngineUnavailableError(str(found["error"].get("detail") or "the engine failed"))
                if "completion" in found:
                    yield Completion.from_dict(found["completion"])
                else:
                    yield Piece.from_dict(found["piece"])

    def check(self, url: str, pool: str) -> str:
        try:
            response = self.probe.request("GET", f"{url}/health", headers=self.headers_for(pool))
        except (httpx.TransportError, OSError):
            return "down"
        return "ready" if response.status_code == 200 else "loading" if response.status_code == 503 else "down"

    def check_all(self) -> None:
        trust = self.refresh()
        pools = {entry["url"]: pool_of(entry) for entries in self.engines().values() for entry in entries}
        for url in sorted(pools):
            self.balancer.mark(url, "down" if trust.refuses(url) else self.check(url, pools[url]))

    def probe_forever(self, stop: threading.Event) -> None:
        while not stop.wait(PROBE_SECONDS):
            try:
                self.check_all()
            except Exception:
                log.exception("engine health check failed")

    def status(self) -> list[dict[str, Any]]:
        return []


class ManagedEngineBackend(EngineBackend):
    def __init__(
        self,
        manager: EngineManager,
        engines: Engines,
        http: HttpClient | None = None,
        placements: Placements = dict,
        trust: Trust = dict,
    ) -> None:
        super().__init__(engines, manager.settings.secret("gateway_token"), http, trust=trust)
        self.manager = manager
        self.placements = placements

    def replicas(self, base: str, pool: str | None = None) -> list[dict[str, str]]:
        found = super().replicas(base, pool)
        local = self.manager.url(base)
        if pool in (None, LOCAL_POOL) and local is not None and all(entry["url"] != local for entry in found):
            found = [{"url": local, "state": "loading", "pool": LOCAL_POOL}, *found]
        return found

    def serves_here(self, base: str, pool: str | None) -> bool:
        if pool is not None:
            return pool == LOCAL_POOL
        found = self.placements().get(base)
        return not found or LOCAL_POOL in found

    def complete(self, request: CompletionRequest) -> Completion:
        self.started(request)
        return super().complete(request)

    def stream(self, request: CompletionRequest) -> Iterator[Event]:
        self.started(request)
        return super().stream(request)

    def started(self, request: CompletionRequest) -> None:
        key = request.base.key
        if not self.serves_here(key, request.pool):
            return
        if not super().replicas(key, request.pool):
            self.manager.ensure_one(request.base)
        self.manager.touch(key)

    def health(self, key: str) -> str | None:
        local = super().replicas(key, LOCAL_POOL)
        if any(self.balancer.state(entry) == "ready" for entry in local):
            return "running"
        return self.manager.health(key, self.probe)

    def status(self) -> list[dict[str, Any]]:
        loaded: list[dict[str, Any]] = []
        for base, (url, _) in list(self.manager.engines.items()):
            try:
                response = self.http.request("GET", f"{url}/health", headers=self.headers_for(LOCAL_POOL))
            except (httpx.TransportError, OSError):
                continue
            if response.status_code == 200:
                loaded.append(response.json() | {"base_model": base})
        return loaded
