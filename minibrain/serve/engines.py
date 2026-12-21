import json
import logging
import socket
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future
from contextlib import ExitStack
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from minibrain.auth.engine_calls import call_headers
from minibrain.gateway.balance import Balancer, sticky_key
from minibrain.ml.completion import Completion, Piece
from minibrain.models.hardware import LOCAL_POOL
from minibrain.releases import refusal
from minibrain.serve.backend import (
    CompletionRequest,
    EngineUnavailableError,
    Event,
    ModelLoadError,
    OutputFormatError,
)
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.serve.tls import EngineTrust, Identities, TrustedClient, address_problem, untrusted_reason
from minibrain.telemetry.trace import forwarded
from minibrain.worker import HttpClient

GENERATE_TIMEOUT = httpx.Timeout(300.0, connect=5.0)
STALL_SECONDS = 60.0
PROBE_TIMEOUT = httpx.Timeout(1.0)
STARTUP_SECONDS = 600.0
START_RETRY_SECONDS = 10
START_WAIT: ContextVar[float | None] = ContextVar("engine_start_wait", default=None)
UNREACHABLE_SECONDS = 30.0
UNREACHED = (httpx.ConnectError, httpx.ConnectTimeout, OSError)
FETCH_WAIT_SECONDS = 60.0
FETCHING = "fetching"
ASKED_SECONDS = 60.0
IDLE_SECONDS = 900.0
KEEP_EVERY = 60.0
PROBE_SECONDS = 5.0
FAILED_STATUS = 500
DEFAULT_PORTS = {"https": 443, "http": 80}
FAILED_STATE = "failed"
HOLD_POLL_SECONDS = 0.5
REASK_SECONDS = 5.0
HOLD_RETRY_SECONDS = 30
LOAD_TIMEOUT = "model_load_timeout"
LOAD_FAILED = "model_load_failed"
STILL_LOADING = "it is still loading"
WAITS = {
    "gpu": "it is waiting for a GPU",
    "machine": "no machine that serves it is online",
    "ports": "its machine has no free engine port",
}

log = logging.getLogger("minibrain.engines")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


Engines = Callable[[], dict[str, list[dict[str, str]]]]
Placements = Callable[[], dict[str, dict[str, int]]]
Trust = Callable[[], dict[str, Any]]
DRAIN_TIMEOUT = httpx.Timeout(10.0, connect=3.0)


def origin(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    return parts.hostname or "", parts.port or DEFAULT_PORTS.get(parts.scheme, 80)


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
        "restarts with TLS when it next hears from the coordinator"
    )


def distrusted(base: str, replicas: list[dict[str, str]], refused: dict[str, str]) -> str | None:
    if not replicas or any(entry["url"] not in refused for entry in replicas):
        return None
    reasons = "; ".join(f"{url}: {refused[url]}" for url in sorted({entry["url"] for entry in replicas}))
    return (
        f"the engine for {base} in {where_of(replicas)} failed this gateway's TLS check ({reasons}); its certificate "
        "is not one coordinator issued for that address, or the coordinator revoked it"
    )


def too_slow(base: str, replicas: list[dict[str, str]], slow: set[str]) -> str | None:
    if not replicas or any(entry["url"] not in slow for entry in replicas):
        return None
    return (
        f"the engine for {base} in {where_of(replicas)} did not start answering within {STALL_SECONDS:.0f} s; "
        "this gateway sends it nothing until its health check passes again"
    )


def cannot_reach(base: str) -> str:
    return f"the engine for {base} cannot be reached right now"


def not_served(base: str) -> str:
    return f"no engine serves {base} right now"


def stalled(base: str) -> EngineUnavailableError:
    message = f"the engine for {base} sent nothing for {STALL_SECONDS:.0f} s, so this gateway ended the answer"
    return EngineUnavailableError(message, public=f"the engine for {base} stopped answering")


def starting(base: str, waiting: str | None) -> EngineUnavailableError:
    public = f"the engine for {base} is starting; try again in {START_RETRY_SECONDS} s"
    return EngineUnavailableError(waiting or public, START_RETRY_SECONDS, public)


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


def failed(response: Any, base: str) -> None:
    if response.status_code in (FAILED_STATUS, 409, 401):
        raise EngineUnavailableError(refusal(response), public=f"the engine for {base} could not answer")
    if response.status_code == 400:
        raise bad_request(response)
    response.raise_for_status()


def bad_request(response: Any) -> Exception:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, dict) and detail.get("code") == "unsupported_parameter":
        return UnsupportedParameterError(str(detail.get("param")), str(detail.get("message")))
    return OutputFormatError(refusal(response))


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
        zone: str | None = None,
    ) -> None:
        self.engines = engines
        self.clock = clock
        self.sleep = sleep
        self.gateway_token = gateway_token
        self.trust_source = trust
        self.trust = EngineTrust()
        self.calls = TrustedClient(GENERATE_TIMEOUT)
        self.streams = TrustedClient(httpx.Timeout(STALL_SECONDS, connect=5.0))
        self.checks = TrustedClient(PROBE_TIMEOUT)
        self.http: HttpClient | None = http
        self.streaming: HttpClient | None = http
        self.probe: HttpClient | None = None
        self.balancer = balancer or Balancer(zone=zone)

    def client(self, kind: TrustedClient, fixed: HttpClient | None, pool: str) -> HttpClient:
        if fixed is not None:
            return fixed
        return kind.for_pool(self.trust, pool, pool == LOCAL_POOL, self.identities(pool))

    def identities(self, pool: str) -> Identities:
        def at(host: str, port: int) -> frozenset[str]:
            entries = [entry for found in self.reachable().values() for entry in found if in_pool(entry, pool)]
            here = [entry for entry in entries if origin(entry["url"]) == (host, port)]
            return frozenset(entry["id"] for entry in here if entry.get("id"))

        return at

    def refresh(self) -> EngineTrust:
        trust = EngineTrust.from_dict(self.trust_source())
        self.trust = trust
        return trust

    def reachable(self) -> dict[str, list[dict[str, str]]]:
        found = self.engines().items()
        return {base: [entry for entry in entries if address_problem(entry["url"]) is None] for base, entries in found}

    def replicas(self, base: str, pool: str | None = None) -> list[dict[str, str]]:
        found = self.reachable().get(base, [])
        return found if pool is None else [entry for entry in found if in_pool(entry, pool)]

    def usable(self, base: str, pool: str | None, trust: EngineTrust) -> list[dict[str, str]]:
        found = self.replicas(base, pool)
        if not found:
            raise EngineUnavailableError(nothing_serves(base, pool), public=not_served(base))
        allowed = [entry for entry in found if not trust.refuses(entry["url"])]
        if not allowed:
            raise EngineUnavailableError(plain_refused(base, found), public=cannot_reach(base))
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
            return self.client(self.calls, self.http, pool).request(
                "POST", f"{url}/generate", json=body, headers=headers
            ), stack
        try:
            streaming = self.client(self.streams, self.streaming, pool)
            streamed = streaming.stream("POST", f"{url}/generate", json=body | {"stream": True}, headers=headers)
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
        patience = START_WAIT.get()
        deadline = started + max(STARTUP_SECONDS, patience or 0.0)
        tried: set[str] = set()
        unreached: set[str] = set()
        slow: set[str] = set()
        refused: dict[str, str] = {}
        waiting: str | None = None
        while True:
            replicas = self.usable(base, request.pool, trust)
            url = self.balancer.choose(replicas, key, tried)
            if url is None:
                untrusted = distrusted(base, replicas, refused)
                if untrusted is not None:
                    raise EngineUnavailableError(untrusted, public=cannot_reach(base))
                late = too_slow(base, replicas, slow)
                if late is not None:
                    raise EngineUnavailableError(late, public=cannot_reach(base))
                if waiting is not None and self.clock() - started > max(FETCH_WAIT_SECONDS, patience or 0.0):
                    raise starting(base, waiting)
                stranded = unreachable(base, replicas, unreached)
                if stranded is not None and self.clock() - started > UNREACHABLE_SECONDS:
                    raise EngineUnavailableError(stranded, public=cannot_reach(base))
                if self.clock() > deadline:
                    raise EngineUnavailableError(f"no engine for {base} is reachable", public=cannot_reach(base))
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
                elif isinstance(error, httpx.ReadTimeout):
                    log.warning("the engine at %s did not start answering within %.0f s", url, STALL_SECONDS)
                    slow.add(url)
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
                failed(response, base)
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
            for line in self.lines_of(response, request.base.key):
                if not line.strip():
                    continue
                try:
                    found = json.loads(line)
                except json.JSONDecodeError as error:
                    raise self.broke(response, request.base.key, "sent a line that is not JSON") from error
                if "error" in found:
                    detail = str(found["error"].get("detail") or "the engine failed")
                    raise EngineUnavailableError(
                        detail, public=f"the engine for {request.base.key} failed while answering"
                    )
                if "completion" in found:
                    yield Completion.from_dict(found["completion"])
                else:
                    yield Piece.from_dict(found["piece"])

    def lines_of(self, response: Any, base: str) -> Iterator[str]:
        try:
            yield from response.iter_lines()
        except httpx.ReadTimeout as error:
            url = str(response.request.url).removesuffix("/generate")
            self.balancer.mark(url, "down")
            log.warning("the engine at %s stalled for %.0f s; ended its answer", url, STALL_SECONDS)
            raise stalled(base) from error
        except httpx.TransportError as error:
            raise self.broke(response, base, f"broke off its answer ({type(error).__name__})") from error

    def broke(self, response: Any, base: str, what: str) -> EngineUnavailableError:
        url = str(response.request.url).removesuffix("/generate")
        self.balancer.mark(url, "down")
        log.warning("the engine at %s %s; ended its answer", url, what)
        return EngineUnavailableError(
            f"the engine at {url} {what}", public=f"the engine for {base} failed while answering"
        )

    def drain(self, url: str, pool: str, routes: list[str], adapters: list[str]) -> dict[str, Any]:
        known = {entry["url"] for entries in self.reachable().values() for entry in entries}
        if url not in known:
            raise LookupError(f"no engine of this gateway's configuration listens at {url}")
        self.refresh()
        return drain_engine(self.client(self.calls, self.http, pool), url, self.headers_for(pool), routes, adapters)

    def check(self, url: str, pool: str) -> str:
        try:
            response = self.client(self.checks, self.probe, pool).request(
                "GET", f"{url}/health", headers=self.headers_for(pool)
            )
        except (httpx.TransportError, OSError):
            return "down"
        return "ready" if response.status_code == 200 else "loading" if response.status_code == 503 else "down"

    def check_all(self) -> None:
        trust = self.refresh()
        pools = {entry["url"]: pool_of(entry) for entries in self.reachable().values() for entry in entries}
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


class Demand:
    def __init__(
        self,
        idle: float = IDLE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        keep: Callable[[str], None] | None = None,
    ) -> None:
        self.idle = idle
        self.clock = clock
        self.keep = keep
        self.asked: dict[str, float] = {}
        self.pools: dict[str, str] = {}
        self.seen: set[str] = set()
        self.kept: dict[str, float] = {}
        self.lock = threading.Lock()

    def ask(self, key: str, pool: str | None = None) -> None:
        with self.lock:
            moment = self.clock()
            self.asked[key] = moment
            self.seen.add(key)
            if pool is not None:
                self.pools[key] = pool
            due = self.keep is not None and moment - self.kept.get(key, -KEEP_EVERY) >= KEEP_EVERY
            if due:
                self.kept[key] = moment
        if due and self.keep is not None:
            self.keep(key)

    def adopt(self, running: Iterable[str], pool: str, placed: Iterable[str] = ()) -> None:
        with self.lock:
            self.seen |= set(placed)
            moment = self.clock()
            for key in set(running) - self.seen:
                self.asked[key] = moment
                self.pools[key] = pool
                self.seen.add(key)

    def recent(self) -> dict[str, str | None]:
        with self.lock:
            moment = self.clock()
            self.asked = {key: at for key, at in self.asked.items() if moment - at <= self.idle}
            self.pools = {key: pool for key, pool in self.pools.items() if key in self.asked}
            return {key: self.pools.get(key) for key in self.asked}

    def placed(self, pool: str) -> set[str]:
        return {key for key, where in self.recent().items() if where == pool}

    def forget(self, key: str) -> bool:
        with self.lock:
            self.pools.pop(key, None)
            return self.asked.pop(key, None) is not None

    def pool_of(self, key: str) -> str | None:
        return self.recent().get(key)


@dataclass(frozen=True)
class Demanded:
    starts: bool
    reason: str | None = None
    waiting_for: str | None = None
    failure: str | None = None
    held_by: str | None = None

    def why(self) -> str:
        found = WAITS.get(self.waiting_for or "")
        if found is None:
            return STILL_LOADING
        return f"{found} held by {self.held_by}" if self.waiting_for == "gpu" and self.held_by else found


Ask = Callable[[str, str | None], Demanded]
Holds = Callable[[str, str | None], float | None]


def no_hold(_base: str, _pool: str | None) -> float | None:
    return None


def minutes_text(seconds: float) -> str:
    minutes = seconds / 60
    return f"{minutes:g} minute{'' if minutes == 1 else 's'}"


def hold_timeout(name: str, hold: float, found: Demanded | None) -> ModelLoadError:
    why = found.why() if found is not None else STILL_LOADING
    public = f"{name} did not finish loading within {minutes_text(hold)}: {why}; try again in {HOLD_RETRY_SECONDS} s"
    detail = f"{public} ({found.reason})" if found is not None and found.reason else public
    return ModelLoadError(detail, public, LOAD_TIMEOUT, HOLD_RETRY_SECONDS)


def start_failed(name: str, found: Demanded) -> ModelLoadError:
    public = f"{name} could not load: {(found.failure or 'its engine failed').lower()}"
    return ModelLoadError(found.reason or public, public, LOAD_FAILED)


def refused(name: str, base: str, pool: str | None, found: Demanded) -> EngineUnavailableError:
    if found.failure is not None:
        return start_failed(name, found)
    return EngineUnavailableError(found.reason or nothing_serves(base, pool), public=not_served(base))


class Wakes:
    def __init__(self, ask: Ask) -> None:
        self.ask = ask
        self.lock = threading.Lock()
        self.pending: dict[tuple[str, str | None], Future[Demanded]] = {}

    def __call__(self, base: str, pool: str | None) -> Demanded:
        place = (base, pool)
        mine: Future[Demanded] = Future()
        with self.lock:
            shared = self.pending.setdefault(place, mine)
        if shared is not mine:
            return shared.result()
        try:
            found = self.ask(base, pool)
        except BaseException as error:
            mine.set_exception(error)
            raise
        else:
            mine.set_result(found)
            return found
        finally:
            with self.lock:
                self.pending.pop(place, None)


class DemandBackend(EngineBackend):
    def __init__(
        self,
        engines: Engines,
        gateway_token: str,
        ask: Ask,
        http: HttpClient | None = None,
        trust: Trust = dict,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        zone: str | None = None,
        holds: Holds = no_hold,
    ) -> None:
        super().__init__(engines, gateway_token, http, trust=trust, clock=clock, sleep=sleep, zone=zone)
        self.ask = ask
        self.wakes = Wakes(lambda base, pool: self.ask(base, pool))
        self.holds = holds

    def serving(self, base: str, pool: str | None) -> bool:
        return any(entry.get("state") != FAILED_STATE for entry in self.replicas(base, pool))

    def hold_now(self, base: str, pool: str | None, hold: float) -> float:
        found = self.holds(base, pool)
        return hold if found is None else found

    def held(self, request: CompletionRequest, stream: bool, hold: float) -> tuple[Any, ExitStack]:
        base, pool, name = request.base.key, request.pool, request.route or request.base.key
        started = self.clock()
        while True:
            if not self.serving(base, pool):
                hold = self.wait_for_copy(request, started, hold)
            token = START_WAIT.set(max(started + hold - self.clock(), 0.0))
            try:
                return EngineBackend.opened(self, request, stream)
            except ModelLoadError:
                raise
            except EngineUnavailableError as error:
                hold = self.hold_now(base, pool, hold)
                if error.retry_after is not None and self.clock() >= started + hold:
                    raise hold_timeout(name, hold, None) from error
                found = self.wakes(base, pool)
                if found.failure is not None:
                    raise start_failed(name, found) from error
                if self.serving(base, pool):
                    raise
            finally:
                START_WAIT.reset(token)

    def wait_for_copy(self, request: CompletionRequest, started: float, hold: float) -> float:
        base, pool, name = request.base.key, request.pool, request.route or request.base.key
        found = self.wakes(base, pool)
        asked = self.clock()
        while not self.serving(base, pool):
            if not found.starts:
                raise refused(name, base, pool, found)
            hold = self.hold_now(base, pool, hold)
            deadline = started + hold
            if self.clock() >= deadline:
                raise hold_timeout(name, hold, found)
            self.sleep(min(HOLD_POLL_SECONDS, max(deadline - self.clock(), 0.0)))
            if self.clock() - asked >= REASK_SECONDS:
                found, asked = self.wakes(base, pool), self.clock()
        return hold

    def opened(self, request: CompletionRequest, stream: bool) -> tuple[Any, ExitStack]:
        base, pool = request.base.key, request.pool
        hold = self.holds(base, pool)
        if hold is not None:
            return self.held(request, stream, hold)
        if not self.replicas(base, pool):
            found = self.ask(base, pool)
            if not found.starts:
                raise EngineUnavailableError(found.reason or nothing_serves(base, pool), public=not_served(base))
            self.wait_for(base, pool)
        return super().opened(request, stream)

    def wait_for(self, base: str, pool: str | None) -> None:
        started = self.clock()
        patience = START_WAIT.get()
        while not self.replicas(base, pool):
            waited = self.clock() - started
            if patience is not None and waited > patience:
                raise starting(base, None)
            if waited > ASKED_SECONDS:
                reason = self.ask(base, pool).reason or nothing_serves(base, pool)
                raise EngineUnavailableError(reason, public=not_served(base))
            self.sleep(1.0)
