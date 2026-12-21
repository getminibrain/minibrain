import contextlib
import json
import logging
import threading
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any

import anyio
import httpx
from anyio import to_thread
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from minibrain.artifacts import ArtifactStore, StreamReader
from minibrain.auth.engine_calls import REFUSED, presents
from minibrain.base_models import BaseModelSpec
from minibrain.coordinator_link import CoordinatorLink
from minibrain.ml.completion import Completion, Piece
from minibrain.models.copies import (
    DiskFullError,
    Progress,
    bucket_client,
    disk_full,
    ensure,
    free_bytes,
    opener_for,
    prune,
)
from minibrain.models.gpus import ran_granted
from minibrain.models.hardware import LOCAL_POOL, NodeReport, report
from minibrain.models.health import CANT_RUN, NO_MEMORY, base_changed
from minibrain.models.machine_metrics import Sampler
from minibrain.releases import refusal_of
from minibrain.serve.backend import (
    UNFINISHED,
    AdapterNotSupportedError,
    AdapterRef,
    CompletionRequest,
    EngineRuntime,
    EngineStoppingError,
    Event,
    OutputFormatError,
    ServerStartError,
    ServingBackend,
    TransformersBackend,
    close_events,
)
from minibrain.serve.dialects import ToolUse
from minibrain.serve.engine_output import (
    DISK_FULL,
    FETCH_FAILED,
    START_TIMEOUT,
    WEIGHTS_MISSING,
    cause_in,
    log_size,
    place_of,
    read_log,
    read_tail,
)
from minibrain.serve.sampling import Sampling, UnsupportedParameterError
from minibrain.serve.select import NoEngineError, choose_engine
from minibrain.serve.structured import Constraint
from minibrain.serve.tls import (
    HTTPS,
    CertificateRefusedError,
    ServingCertificate,
    asker,
    obtain,
    stays_plain,
    with_scheme,
)
from minibrain.telemetry.context import RequestContext
from minibrain.telemetry.logs import configure_logging
from minibrain.worker import HttpClient

FETCHING = "fetching"
LOADING = "loading"
NDJSON = "application/x-ndjson"
COPY_LOCK = ".copying"
GIB = 1024**3
START_TIMEOUT_SECONDS = 1800.0
PROGRESS_SECONDS = 30.0
DISK_CHECK_SECONDS = 15.0
Fetch = Callable[[Progress], Any]


def fetching_detail(base: str, where: str, progress: Progress) -> dict[str, Any]:
    share = f"{progress.done / GIB:.1f} of {progress.total / GIB:.1f} GB" if progress.total else "checking its files"
    message = f"{base} is fetching its weights in {where}: {share}; try again when it finishes"
    return {"state": FETCHING, "done": progress.done, "total": progress.total, "message": message}


class AdapterBody(BaseModel):
    name: str
    artifact: dict[str, Any]
    base_hash: str | None = None


class GenerateBody(BaseModel):
    messages: list[dict[str, Any]] = []
    prompt: str | None = None
    adapter: AdapterBody | None = None
    max_tokens: int | None = None
    constraint: Constraint | None = None
    route: str | None = None
    sampling: dict[str, Any] = {}
    tools: list[dict[str, Any]] = []
    tool_choice: str | dict[str, Any] | None = None
    parallel_tool_calls: bool = True
    reasoning: str | None = None
    template_extra: dict[str, Any] = {}
    stream: bool = False

    def request(self, spec: BaseModelSpec, adapter: AdapterRef | None) -> CompletionRequest:
        return CompletionRequest(
            spec,
            self.messages,
            adapter,
            self.max_tokens,
            self.constraint,
            self.route,
            sampling=Sampling.from_dict(self.sampling),
            tools=ToolUse(tuple(self.tools), self.tool_choice, self.parallel_tool_calls),
            reasoning=self.reasoning,
            template_extra=dict(self.template_extra),
            prompt=self.prompt,
        )


class DrainBody(BaseModel):
    routes: list[str] = []
    adapters: list[str] = []


class DrainResult(BaseModel):
    in_flight: int
    total: int
    loaded: list[str]


class Flights:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.routes: Counter[str] = Counter()
        self.adapters: Counter[str] = Counter()
        self.total = 0

    @contextmanager
    def flying(self, route: str | None, adapter: str | None) -> Iterator[None]:
        with self.lock:
            self.total += 1
            self.routes[route or ""] += 1
            self.adapters[adapter or ""] += 1
        try:
            yield
        finally:
            with self.lock:
                self.total -= 1
                self.routes[route or ""] -= 1
                self.adapters[adapter or ""] -= 1

    def on_routes(self, routes: list[str]) -> int:
        with self.lock:
            return sum(self.routes[route] for route in set(routes))

    def busy(self, adapter: str) -> bool:
        with self.lock:
            return self.adapters[adapter] > 0


def loaded_adapters(serving: ServingBackend, base: str) -> set[str]:
    found = next((item for item in serving.status() if item.get("base_model") == base), None)
    return set((found or {}).get("adapters") or [])


def unload_adapter(serving: ServingBackend, name: str) -> None:
    unload = getattr(serving, "unload_adapter", None)
    if unload is not None:
        unload(name)


def artifact_fetcher(store: ArtifactStore, http: HttpClient, token: str):
    headers = {"Authorization": f"Bearer {token}"}

    def materialize(artifact: dict[str, Any]) -> Path:
        if not store.has(artifact["id"]):
            with http.stream("GET", f"/internal/gateway/artifacts/{artifact['id']}", headers=headers) as response:
                response.raise_for_status()
                store.put_stream(StreamReader(response.iter_bytes()), expected=artifact["id"])
        return store.materialize(artifact["id"], artifact["packing"], artifact["name"])

    return materialize


UNSUPPORTED = "unsupported_parameter"


def events_of(serving: ServingBackend, request: CompletionRequest) -> Iterator[Event]:
    stream = getattr(serving, "stream", None)
    if stream is not None:
        yield from stream(request)
        return
    completion = serving.complete(request)
    yield Piece(content=completion.text, tool_calls=completion.tool_calls, reasoning=completion.reasoning or "")
    yield completion


def event_line(event: Event) -> str:
    key = "completion" if isinstance(event, Completion) else "piece"
    return json.dumps({key: event.as_dict()}) + "\n"


def answered(completion: Completion, adapter: AdapterRef | None) -> None:
    on = f" with {adapter.name}" if adapter is not None else ""
    log.info(
        "answered%s in %.0f ms: %d prompt and %d completion tokens",
        on,
        completion.seconds * 1000,
        completion.prompt_tokens,
        completion.completion_tokens,
    )


def ndjson(first: Event, events: Iterator[Event]) -> Generator[str]:
    try:
        yield event_line(first)
        for event in events:
            yield event_line(event)
    except Exception as error:
        log.exception("the engine failed in the middle of an answer")
        yield json.dumps({"error": {"status": 500, "detail": str(error) or type(error).__name__}}) + "\n"
    finally:
        close_events(events)


class ClosingStream(StreamingResponse):
    def __init__(self, lines: Generator[str], media_type: str = NDJSON) -> None:
        super().__init__(lines, media_type=media_type)
        self.lines = lines

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await to_thread.run_sync(self.lines.close)


def unsupported_detail(error: UnsupportedParameterError) -> dict[str, str]:
    return {"code": UNSUPPORTED, "param": error.param, "message": error.message}


ANNOUNCE_SECONDS = 10.0
RETRY_REFUSED_AFTER = 6
PRUNE_EVERY = 60

log = logging.getLogger("minibrain.engine")


INSTALL_HINTS = {
    "llama_cpp": "install minibrain[llamacpp] on that machine",
    "mlx_lm": "install minibrain[mlx] on that machine",
    "sglang": "install SGLang on that machine or set MINIBRAIN_SGLANG_PYTHON",
    "vllm": "install vLLM on that machine or set MINIBRAIN_VLLM_PYTHON",
}


def out_of_memory(error: BaseException) -> bool:
    text = str(error).lower()
    return isinstance(error, MemoryError) or type(error).__name__ == "OutOfMemoryError" or "out of memory" in text


def first_line(error: BaseException, limit: int = 300) -> str:
    return str(error).splitlines()[0][:limit].rstrip(".") if str(error).strip() else type(error).__name__


def weights_missing(error: BaseException) -> bool:
    return isinstance(error, FileNotFoundError) or cause_in([f"{type(error).__name__}: {error}"]) == WEIGHTS_MISSING


def no_room(error: BaseException) -> bool:
    return out_of_memory(error) or (isinstance(error, ServerStartError) and error.reason == NO_MEMORY)


def load_failure(error: BaseException, spec: BaseModelSpec, where: str) -> dict[str, str]:
    if no_room(error):
        message = f"Ran out of memory loading {spec.key} in {where}: {first_line(error, 200)}."
        return {"code": NO_MEMORY, "error": message}
    if isinstance(error, ModuleNotFoundError) and error.name:
        hint = INSTALL_HINTS.get(error.name.split(".")[0], f"install the Python package {error.name}")
        message = f"Cannot load {spec.key} in {where}: {error.name} is not installed; {hint}."
        return {"code": CANT_RUN, "error": message}
    if isinstance(error, NoEngineError):
        return {"code": CANT_RUN, "error": f"Cannot serve {spec.key} in {where}: {error}."}
    if weights_missing(error):
        message = f"Could not read the weights of {spec.key} in {where}: {first_line(error)}."
        return {"code": WEIGHTS_MISSING, "error": message}
    code = error.reason if isinstance(error, ServerStartError) else CANT_RUN
    return {"code": code, "error": f"Could not load {spec.key} in {where}: {first_line(error)}."}


def start_timeout_failure(spec: BaseModelSpec, where: str, seconds: float) -> dict[str, str]:
    minutes = max(1, round(seconds / 60))
    message = f"{spec.key} in {where} was still loading after {minutes} min; minibrain stopped waiting for it."
    return {"code": START_TIMEOUT, "error": message}


class LogShipper:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.shipped = -1
        self.sending = -1

    def tail(self) -> list[str]:
        return read_tail(self.path) if self.path is not None else []

    def changed(self) -> str | None:
        if self.path is None:
            return None
        size = log_size(self.path)
        if size == self.shipped:
            return None
        self.sending = size
        return read_log(self.path)

    def delivered(self) -> None:
        self.shipped = self.sending

    def body(self) -> dict[str, Any]:
        found = {"tail": self.tail()}
        text = self.changed()
        return found | ({"log": text} if text is not None else {})


def rested(stop: threading.Event, nudge: threading.Event | None) -> bool:
    if nudge is None:
        return stop.wait(ANNOUNCE_SECONDS)
    nudge.wait(ANNOUNCE_SECONDS)
    nudge.clear()
    return stop.is_set()


class Announcer:
    def __init__(
        self,
        client: HttpClient,
        token: str,
        body: Callable[[], dict[str, Any]],
        tick: Callable[[], Any] | None = None,
        phase: Callable[[], str] = lambda: LOADING,
        answered: Callable[[dict[str, Any]], None] = lambda _reply: None,
    ) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"}
        self.body = body
        self.tick = tick
        self.phase = phase
        self.answered = answered
        self.count = 0
        self.link = CoordinatorLink(log, "through this machine's worker", "the worker's --coordinator")

    def announce(self, state: str) -> None:
        body = self.body() | {"state": state}
        response = self.client.request("POST", "/internal/gateway/engines", json=body, headers=self.headers)
        response.raise_for_status()
        self.answered(response.json())

    def forever(
        self,
        ready: threading.Event,
        stop: threading.Event,
        failed: threading.Event | None = None,
        nudge: threading.Event | None = None,
    ) -> None:
        while True:
            try:
                self.announce("failed" if failed and failed.is_set() else "ready" if ready.is_set() else self.phase())
                self.link.back()
            except Exception as error:
                refused = refusal_of(error)
                if refused is not None:
                    self.link.tell(logging.ERROR, f"the coordinator refused this engine: {refused}")
                else:
                    self.link.lost(error, "this engine keeps serving and announces itself again when it answers")
            self.count += 1
            if self.tick is not None and self.count % PRUNE_EVERY == 0:
                try:
                    self.tick()
                except Exception:
                    log.warning("could not check this machine's model copies against the coordinator")
            if rested(stop, nudge):
                return

    def farewell(self) -> None:
        try:
            self.announce("stopped")
        except Exception:
            log.warning("could not tell the coordinator that this engine stopped")


def make_backend(
    engine: str, materialize: Callable[[dict[str, Any]], Path], node: NodeReport | None = None
) -> EngineRuntime:
    if engine == "mlx":
        from minibrain.serve.mlx_backend import MlxBackend

        return MlxBackend(materialize)
    if engine == "llamacpp":
        from minibrain.serve.llamacpp_backend import LlamaCppBackend

        return LlamaCppBackend(node)
    if engine == "sglang":
        from minibrain.serve.sglang_backend import SglangBackend, StoreHosts

        return SglangBackend(materialize, stores=StoreHosts())
    if engine == "vllm":
        from minibrain.serve.vllm_backend import VllmBackend

        return VllmBackend(materialize)
    return TransformersBackend(materialize)


def close_backend(backend: Any) -> None:
    closing = getattr(backend, "close", None)
    if closing is not None:
        with contextlib.suppress(Exception):
            closing()


def no_adoption(backend: EngineRuntime) -> None:
    return None


def load_backend(
    spec: BaseModelSpec,
    node: NodeReport,
    requested: str | None,
    materialize: Callable[[dict[str, Any]], Path],
    adopt: Callable[[EngineRuntime], None] = no_adoption,
) -> tuple[str, EngineRuntime]:
    engine = choose_engine(node, spec.format, requested)
    backend = make_backend(engine, materialize, node)
    adopt(backend)
    try:
        backend.load(spec)
    except EngineStoppingError:
        raise
    except Exception as error:
        if requested not in (None, "auto") or engine == "transformers" or spec.format == "gguf" or no_room(error):
            raise
        log.exception("%s could not load %s; falling back to transformers", engine, spec.key)
        close_backend(backend)
        engine, backend = "transformers", TransformersBackend(materialize)
        adopt(backend)
        backend.load(spec)
    return engine, backend


class Starting:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.stopping = False
        self.backends: list[Any] = []

    def adopt(self, backend: EngineRuntime) -> None:
        with self.lock:
            if self.stopping:
                close_backend(backend)
                raise EngineStoppingError("this engine is stopping, so it does not load its model")
            self.backends.append(backend)

    def stop(self) -> list[Any]:
        with self.lock:
            self.stopping = True
            found, self.backends = self.backends, []
        return found


def with_weights(spec: BaseModelSpec, materialize: Callable[[dict[str, Any]], Path]) -> BaseModelSpec:
    if spec.artifact is None:
        return spec
    return replace(spec, path=str(materialize(spec.artifact)), artifact=None)


def weights_first(
    fetch: Fetch | None, materialize: Callable[[dict[str, Any]], Path], held: dict[str, BaseModelSpec]
) -> Fetch | None:
    if held["spec"].artifact is None:
        return fetch

    def fetched(progress: Progress) -> None:
        if fetch is not None:
            fetch(progress)
        held["spec"] = with_weights(held["spec"], materialize)

    return fetched


def listing_of(client: HttpClient, token: str, key: str) -> dict[str, Any]:
    response = client.request("GET", f"/internal/gateway/bases/{key}", headers={"Authorization": f"Bearer {token}"})
    response.raise_for_status()
    return dict(response.json())


@contextmanager
def one_copier(folder: Path) -> Iterator[None]:
    import fcntl

    folder.parent.mkdir(parents=True, exist_ok=True)
    with (folder.parent / COPY_LOCK).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def copy_base(
    client: HttpClient, token: str, found: dict[str, Any], key: str, folder: Path, progress: Progress | None = None
) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    with bucket_client() as bucket, one_copier(folder):
        files_url = f"/internal/gateway/bases/{key}/files"
        opener = opener_for(found, client, files_url, headers, bucket, lambda: listing_of(client, token, key))
        ensure(folder, found["files"], opener, found.get("content_hash"), progress)


def remote_base(client: HttpClient, token: str, key: str, folder: Path) -> tuple[BaseModelSpec, Fetch]:
    found = listing_of(client, token, key)
    spec = replace(BaseModelSpec.from_dict(found["spec"]), path=str(folder))
    return spec, lambda progress: copy_base(client, token, found, key, folder, progress)


def prune_engines(client: HttpClient, token: str, root: Path) -> list[str]:
    response = client.request("GET", "/internal/gateway/bases", headers={"Authorization": f"Bearer {token}"})
    response.raise_for_status()
    return prune(root, dict(response.json()["bases"]), lambda entry: entry / "weights")


@dataclass(frozen=True)
class Secured:
    url: str
    serving: ServingCertificate | None = None
    refused: dict[str, str] | None = None


def engine_tls(
    client: HttpClient,
    token: str,
    url: str,
    pool: str,
    host: str,
    identity: str,
    base: str,
    sleep: Callable[[float], None] = time.sleep,
) -> Secured:
    if stays_plain(url):
        return Secured(url)
    address = with_scheme(url, HTTPS)
    serving = ServingCertificate(asker(client, token, {"id": identity, "host": host, "pool": pool, "url": address}))
    try:
        if obtain(serving, sleep):
            return Secured(address, serving)
    except CertificateRefusedError as error:
        message = f"Cannot serve {base} in {place_of(pool, host)} over TLS: {error}."
        return Secured(url, refused={"code": CANT_RUN, "error": message})
    return Secured(url)


def create_engine_app(
    spec: BaseModelSpec,
    base_url: str,
    token: str,
    home: Path,
    backend: ServingBackend | None = None,
    http: HttpClient | None = None,
    url: str | None = None,
    pool: str = LOCAL_POOL,
    node: NodeReport | None = None,
    requested: str | None = None,
    fetch: Fetch | None = None,
    sampler: Sampler | None = None,
    call_token: str | None = None,
    identity: str | None = None,
    tls: ServingCertificate | None = None,
    restart: Callable[[], None] | None = None,
    refused: dict[str, str] | None = None,
    log_file: Path | None = None,
    start_timeout: float = START_TIMEOUT_SECONDS,
) -> FastAPI:
    base = spec.key
    store = ArtifactStore(home / "artifacts", home / "cache")
    client: HttpClient = http or httpx.Client(base_url=base_url, timeout=httpx.Timeout(120.0, connect=10.0))
    materialize = artifact_fetcher(store, client, token)
    held = {"spec": spec}
    fetch = weights_first(fetch, materialize, held)
    ready = threading.Event()
    failed = threading.Event()
    nudge = threading.Event()
    flights = Flights()
    starting = Starting()
    progress = Progress()
    phase = {"now": FETCHING if fetch is not None else LOADING}
    shipper = LogShipper(log_file)
    current: dict[str, Any] = {
        "engine": requested or "transformers",
        "backend": backend,
        "failure": None,
        "host": f"pool {pool}",
        "call_token": call_token,
        "replies": 0,
    }

    def learn(reply: dict[str, Any]) -> None:
        shipper.delivered()
        current["call_token"] = reply.get("call_token") or current["call_token"]
        current["replies"] += 1
        if reply.get("restart") and restart is not None:
            log.warning("restarting this engine: the coordinator asked to retry it")
            restart()
            return
        if refused is not None and current["replies"] >= RETRY_REFUSED_AFTER:
            log.warning("asking the coordinator for this engine's certificate again")
            if restart is not None:
                restart()
            return
        if "tls" in reply and current["failure"] is None and wrong_mode(bool(reply["tls"])):
            log.warning("engine TLS is now %s; restarting this engine", "on" if reply["tls"] else "off")
            if restart is not None:
                restart()
            return
        if tls is not None and tls.due():
            renew()

    def wrong_mode(required: bool) -> bool:
        return url is not None and (required and not stays_plain(url)) != (tls is not None)

    def renew() -> None:
        try:
            renewed = tls is not None and tls.renew()
        except Exception as error:
            log.warning("could not renew this engine's certificate (%s); trying again", error)
            return
        if renewed:
            log.info("renewed this engine's certificate")
        elif restart is not None:
            restart()

    def gateways_only(authorization: Annotated[str, Header()] = "") -> None:
        expected: str | None = current["call_token"]
        if expected is None:
            raise HTTPException(status_code=503, detail=LOADING)
        if not presents(authorization, expected):
            raise HTTPException(status_code=401, detail=REFUSED)

    def announced() -> dict[str, Any]:
        measured = {"metrics": sampler.body()} if sampler is not None else {}
        output = shipper.body() if current["failure"] is not None else {}
        busy = {"in_flight": flights.total}
        return {"engine": current["engine"]} | (current["failure"] or {}) | measured | output | busy

    def fail(failure: dict[str, str]) -> None:
        current["failure"] = failure
        failed.set()
        nudge.set()

    def recovered() -> None:
        if current["failure"] is not None and current["failure"].get("code") == START_TIMEOUT:
            log.info("%s finished loading after all", spec.key)
            current["failure"] = None
            failed.clear()

    def too_slow(hardware: NodeReport) -> None:
        if not ready.is_set() and not failed.is_set():
            log.error("%s did not finish loading within %.0f s", spec.key, start_timeout)
            fail(start_timeout_failure(spec, place_of(pool, hardware.host), start_timeout))

    def log_progress(stop: threading.Event) -> None:
        while not stop.wait(PROGRESS_SECONDS):
            log.info("%s", fetching_detail(base, current["host"], progress)["message"])

    def room_again(error: DiskFullError) -> bool:
        while not starting.stopping:
            time.sleep(DISK_CHECK_SECONDS)
            try:
                free = free_bytes(error.folder)
            except OSError:
                continue
            if free >= error.needed and not starting.stopping:
                log.warning("copying the weights of %s again: its disk has room now", spec.key)
                progress.done = 0
                current["failure"] = None
                failed.clear()
                nudge.set()
                return True
        return False

    def fetch_weights(fetch: Fetch, hardware: NodeReport) -> bool:
        where = place_of(pool, hardware.host)
        while True:
            try:
                fetch(progress)
                return True
            except Exception as error:
                if not disk_full(error):
                    log.exception("could not fetch the weights of %s", spec.key)
                    fail(
                        {"code": FETCH_FAILED, "error": f"Could not fetch {spec.key} in {where}: {first_line(error)}."}
                    )
                    return False
                message = f"No disk space left in {where} for the weights of {spec.key}: {first_line(error)}."
                log.error("%s", message)
                fail({"code": DISK_FULL, "error": message})
                if not isinstance(error, DiskFullError) or not room_again(error):
                    return False

    def prepare(hardware: NodeReport) -> None:
        if fetch is not None:
            fetched = threading.Event()
            threading.Thread(target=log_progress, args=(fetched,), daemon=True).start()
            try:
                if not fetch_weights(fetch, hardware):
                    return
            finally:
                fetched.set()
            log.info("fetched the weights of %s (%d bytes)", spec.key, progress.done)
        phase["now"] = LOADING
        if current["backend"] is None:
            watchdog = threading.Timer(start_timeout, too_slow, args=(hardware,))
            watchdog.daemon = True
            watchdog.start()
            try:
                current["engine"], current["backend"] = load_backend(
                    held["spec"], hardware, requested, materialize, starting.adopt
                )
            except EngineStoppingError:
                return
            except Exception as error:
                if starting.stopping:
                    return
                log.exception("could not load %s", spec.key)
                fail(load_failure(error, spec, place_of(pool, hardware.host)))
                return
            finally:
                watchdog.cancel()
            recovered()
        ready.set()
        nudge.set()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        stop = threading.Event()
        hardware = node or report()
        current["host"] = place_of(pool, hardware.host)
        if current["backend"] is None:
            try:
                current["engine"] = choose_engine(hardware, spec.format, requested)
            except NoEngineError as error:
                fail(load_failure(error, spec, current["host"]))
        announcer: Announcer | None = None
        if refused is not None:
            fail(refused)
        if url is not None:
            body = {"id": identity or uuid.uuid4().hex, "host": hardware.host, "url": url, "base_model": base}
            body |= {"pool": pool, "hardware": {} if ran_granted() else hardware.as_dict(), "managed": True}
            announcer = Announcer(
                client,
                token,
                lambda: body | announced(),
                lambda: prune_engines(client, token, home.parent),
                lambda: phase["now"],
                learn,
            )
            threading.Thread(target=announcer.forever, args=(ready, stop, failed, nudge), daemon=True).start()
        if refused is None and fetch is None and current["backend"] is not None:
            ready.set()
        elif refused is None and current["failure"] is None:
            threading.Thread(target=prepare, args=(hardware,), daemon=True).start()
        yield
        stop.set()
        nudge.set()
        loading = starting.stop()
        if announcer is not None:
            announcer.farewell()
        for found in {id(item): item for item in [*loading, current["backend"]] if item is not None}.values():
            close_backend(found)

    app = FastAPI(
        title=f"minibrain engine {base}",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        dependencies=[Depends(gateways_only)],
    )
    app.add_middleware(RequestContext)

    @app.get("/health")
    def health() -> dict[str, Any]:
        if current["failure"] is not None:
            raise HTTPException(status_code=500, detail=current["failure"]["error"])
        serving: ServingBackend | None = current["backend"]
        if phase["now"] == FETCHING:
            raise HTTPException(status_code=503, detail=fetching_detail(base, current["host"], progress))
        if not ready.is_set() or serving is None:
            raise HTTPException(status_code=503, detail=LOADING)
        loaded = next((item for item in serving.status() if item["base_model"] == base), None)
        return {
            "base_model": base,
            "engine": current["engine"],
            "adapters": (loaded or {}).get("adapters", []),
            "device": (loaded or {}).get("device"),
        }

    def flown(body: GenerateBody, serving: ServingBackend, adapter: AdapterRef | None) -> Iterator[Event]:
        with flights.flying(body.route, adapter.name if adapter else None):
            for event in events_of(serving, body.request(spec, adapter)):
                if isinstance(event, Completion):
                    answered(event, adapter)
                yield event

    @app.post("/generate", response_model=None)
    def generate(body: GenerateBody) -> dict[str, Any] | StreamingResponse:
        if current["failure"] is not None:
            raise HTTPException(status_code=500, detail=current["failure"]["error"])
        serving: ServingBackend | None = current["backend"]
        if phase["now"] == FETCHING:
            raise HTTPException(status_code=503, detail=fetching_detail(base, current["host"], progress))
        if not ready.is_set() or serving is None:
            raise HTTPException(status_code=503, detail=LOADING)
        if body.adapter is not None:
            mismatch = base_changed(body.adapter.name, base, body.adapter.base_hash, spec.content_hash)
            if mismatch is not None:
                raise HTTPException(status_code=409, detail=mismatch)
        adapter = AdapterRef(body.adapter.name, body.adapter.artifact) if body.adapter else None
        try:
            if body.stream:
                events = flown(body, serving, adapter)
                first = next(events, None)
                if first is None:
                    raise HTTPException(status_code=503, detail=UNFINISHED)
                return ClosingStream(ndjson(first, events))
            with flights.flying(body.route, adapter.name if adapter else None):
                completion = serving.complete(body.request(spec, adapter))
            answered(completion, adapter)
        except AdapterNotSupportedError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except OutputFormatError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except UnsupportedParameterError as error:
            raise HTTPException(status_code=400, detail=unsupported_detail(error)) from error
        return completion.as_dict()

    @app.post("/drain")
    def drain(body: DrainBody) -> DrainResult:
        serving: ServingBackend | None = current["backend"]
        in_flight = flights.on_routes(body.routes)
        if serving is None:
            return DrainResult(in_flight=in_flight, total=flights.total, loaded=[])
        if in_flight == 0:
            for name in body.adapters:
                if not flights.busy(name):
                    unload_adapter(serving, name)
        loaded = loaded_adapters(serving, base)
        return DrainResult(
            in_flight=in_flight, total=flights.total, loaded=[name for name in body.adapters if name in loaded]
        )

    return app
