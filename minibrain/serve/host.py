import ipaddress
import logging
import os
import socket
import threading
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from minibrain.console import Say, quiet
from minibrain.models.engine_waits import PORTS
from minibrain.models.gpus import Grant, launch_of, on_gpus, slot_copy, slot_model
from minibrain.models.hardware import LOCAL_POOL
from minibrain.runners import Processes, Runner, Running
from minibrain.serve.engine_output import LOG_FOLDER, FailureReport, engine_runs, exits_of
from minibrain.serve.engine_socket import EngineSocket
from minibrain.supervise import OWNER_ENV, SLOT_ENV, python_module, reap
from minibrain.worker import CoordinatorClient, WorkerConfig

ENGINE_KEY_ENV = "MINIBRAIN_ENGINE_TOKEN"
DEFAULT_PORTS_RANGE = range(8300, 8400)
NOT_PLACED = "it is no longer placed on this machine"
UNLOADED = "unloaded to free its GPUs; it loads again on the next request"

log = logging.getLogger("minibrain.host")


class AdvertiseError(RuntimeError):
    pass


Resolve = Callable[[str], list[str]]
RouteTo = Callable[[str, int], str | None]
DEFAULT_PORTS = {"https": 443, "http": 80}
LOOPBACK = "127.0.0.1"


def addresses_of(name: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(name, None)})
    except OSError:
        return []


def route_to(host: str, port: int) -> str | None:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
    except OSError:
        return None
    for family, kind, proto, _, address in found:
        try:
            with socket.socket(family, kind, proto) as probe:
                probe.connect(address)
                return str(probe.getsockname()[0])
        except OSError:
            continue
    return None


def loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address.split("%", 1)[0]).is_loopback
    except ValueError:
        return address == "localhost"


def unreachable(name: str, found: list[str], coordinator_url: str, pool: str) -> str:
    resolved = ", ".join(found) if found else "no address"
    return (
        f"This machine's name {name} resolves to {resolved}, which gateways on other machines cannot reach, and no "
        f"other address of this machine reaches the coordinator at {coordinator_url}. Pass the address or name "
        f"other machines reach "
        f"it at: minibrain worker --pool {pool} --advertise <address> (add --engine-bind 0.0.0.0 to listen on every "
        "interface), or --no-serve to run jobs only."
    )


def machine_name() -> str:
    found = socket.getfqdn()
    return found if found and not found.endswith(".arpa") else socket.gethostname()


def advertise_address(
    explicit: str | None,
    coordinator_url: str,
    pool: str,
    name: str | None = None,
    resolve: Resolve = addresses_of,
    route: RouteTo = route_to,
) -> str:
    if explicit:
        return explicit
    if pool == LOCAL_POOL:
        return LOOPBACK
    name = name or machine_name()
    found = resolve(name)
    if found and not all(loopback(address) for address in found):
        return name
    parts = urlsplit(coordinator_url)
    coordinator_host = parts.hostname or ""
    if loopback(coordinator_host):
        log.warning("%s resolves to %s: only gateways on this machine reach its engines", name, found or "nothing")
        return name if found else "127.0.0.1"
    source = route(coordinator_host, parts.port or DEFAULT_PORTS.get(parts.scheme, 80))
    if source is None or loopback(source):
        raise AdvertiseError(unreachable(name, found, coordinator_url, pool))
    log.warning(
        "%s resolves to %s; engines advertise %s, the address that reaches the coordinator", name, found, source
    )
    return source


Launch = Callable[[str, str, dict[str, str]], Running]


def engine_command(
    config: WorkerConfig, key: str, port: int, advertise: str, bind: str, socket_path: str, engine: str
) -> list[str]:
    return [
        *python_module("minibrain.cli", "engine"),
        "--model",
        key,
        "--pool",
        config.pool,
        "--socket",
        socket_path,
        "--host",
        bind,
        "--port",
        str(port),
        "--url",
        f"http://{advertise}:{port}",
        "--engine",
        engine,
        "--parent",
        str(os.getpid()),
    ]


def bindable(host: str, port: int) -> bool:
    try:
        with socket.create_server((host, port)):
            return True
    except OSError:
        return False


class PortsTakenError(RuntimeError):
    pass


def ports_taken(ports: range, bind: str) -> str:
    return (
        f"every engine port from {ports.start} to {ports.stop - 1} on {bind} is in use; free one, or give the worker "
        "more with --engine-ports"
    )


def serving_text(advertise: str, bind: str, tls: bool) -> str:
    listening = f", listening on {bind}" if bind != advertise else ""
    if loopback(advertise):
        state = "engine TLS off, as only this machine reaches a loopback address"
    else:
        state = f"engine TLS {'on' if tls else 'off'}"
    return f"Serving engines at {advertise}{listening}; {state}"


def engine_label(slot: str) -> str:
    copy = slot_copy(slot)
    return slot_model(slot) if copy == 1 else f"{slot_model(slot)} (copy {copy})"


class EngineHost:
    def __init__(
        self,
        config: WorkerConfig,
        client: CoordinatorClient,
        advertise: str | None = None,
        bind: str | None = None,
        launch: Launch | None = None,
        ports: range = DEFAULT_PORTS_RANGE,
        engine: str = "auto",
        say: Say = quiet,
        runner: Runner | None = None,
    ) -> None:
        self.runner = runner or Processes()
        self.grants: dict[str, Grant | None] = {}
        self.config = config
        self.client = client
        self.advertise = advertise or machine_name()
        self.bind = bind or self.advertise
        self.launch = launch or self.start
        self.ports = ports
        self.engine = engine
        self.say = say
        self.announced = False
        self.running: dict[str, Running] = {}
        self.held: dict[str, int] = {}
        self.waits: dict[str, str] = {}
        self.blocked: dict[str, str] = {}
        self.lock = threading.Lock()
        self.socket: EngineSocket | None = None

    def port_for(self, key: str) -> int:
        taken = set(self.held.values())
        for port in self.ports:
            if port not in taken and bindable(self.bind, port):
                self.held[key] = port
                return port
        raise PortsTakenError(ports_taken(self.ports, self.bind))

    def socket_path(self) -> str:
        if self.socket is None:
            self.socket = EngineSocket(self.config.api_url)
            self.socket.start()
        return str(self.socket.path)

    def start(self, slot: str, token: str, env: dict[str, str]) -> Running:
        key = slot_model(slot)
        port = self.port_for(slot)
        command = engine_command(self.config, key, port, self.advertise, self.bind, self.socket_path(), self.engine)
        exits = exits_of(key, self.config.pool, self.config.host, f"http://{self.advertise}:{port}", self.report)
        runs = engine_runs(self.config.home / LOG_FOLDER, exits)
        gpus = self.grants.get(slot)
        marks = {OWNER_ENV: self.owner, SLOT_ENV: slot}
        return self.runner.engine(f"engine {slot}", command, {ENGINE_KEY_ENV: token} | marks | env, gpus, runs)

    @property
    def owner(self) -> str:
        return str(self.config.home.resolve())

    def reap(self) -> None:
        for slot, count in sorted(reap(self.owner, set(self.running)).items()):
            noun = "process" if count == 1 else "processes"
            log.warning("ended %d leftover engine %s of %s that outlived its engine", count, noun, slot or "an engine")
            self.say(f"Ended {count} leftover engine {noun} of {engine_label(slot) if slot else 'an engine'}")

    def report(self, failure: FailureReport) -> None:
        log.warning("%s", failure.error)
        self.client.engine_failed(failure)

    def wait(self, key: str, reason: str) -> None:
        if self.waits.get(key) != reason:
            log.warning("not starting the engine for %s yet: %s", key, reason)
        self.waits[key] = reason

    def begin(self, key: str, item: dict[str, Any], token: str) -> None:
        grant = Grant.from_dict(item["gpu"]) if item.get("gpu") else None
        where = on_gpus(grant)
        self.grants[key] = grant
        try:
            started = self.launch(key, token, grant.engine_env(os.environ) if grant is not None else {})
        except PortsTakenError as error:
            self.wait(key, str(error))
            self.blocked[key] = PORTS
            return
        except BaseException:
            self.held.pop(key, None)
            raise
        finally:
            self.grants.pop(key, None)
        log.info("started an engine for %s in pool %s%s", key, self.config.pool, where)
        self.say(f"Engine for {engine_label(key)} starting{where}")
        self.running[key] = started
        self.waits.pop(key, None)
        self.blocked.pop(key, None)
        if grant is not None:
            self.config.engine_gpus[key] = grant.as_dict()

    def announce(self, tls: bool) -> None:
        if not self.announced:
            self.announced = True
            self.say(serving_text(self.advertise, self.bind, tls))

    def running_keys(self) -> list[str]:
        with self.lock:
            return sorted(self.running)

    def waiting(self) -> dict[str, str]:
        with self.lock:
            return dict(sorted(self.blocked.items()))

    def apply(self, found: dict[str, Any]) -> None:
        if found.get("engines") is None:
            return
        self.announce(bool(found.get("engine_tls")))
        items = {str(item.get("slot") or item["model"]): item for item in found["engines"]}
        wanted = set(items)
        token = str(found.get("engine_token") or "")
        with self.lock:
            relaunched = [key for key in sorted(wanted & self.running.keys()) if self.relaunched(key, items[key])]
            for key in sorted(wanted & self.running.keys()):
                if key not in relaunched and self.changed(key, items[key]):
                    self.config.engine_gpus[key] = dict(items[key]["gpu"])
            for key in relaunched:
                log.info("restarting the engine for %s on its new GPU share", key)
                self.stop(key)
                self.say(f"Engine for {engine_label(key)} restarting on its new GPU share")
            unloaded = set(found.get("unloaded") or [])
            for key in sorted(self.running.keys() - wanted):
                why = UNLOADED if slot_model(key) in unloaded else NOT_PLACED
                log.info("stopping the engine for %s: %s", key, why)
                self.stop(key)
                self.say(f"Engine for {engine_label(key)} stopped: {why}")
            starting = [key for key in sorted(wanted - self.running.keys()) if not items[key].get("waiting")]
            if starting:
                self.reap()
            for key in sorted(wanted - self.running.keys()):
                if items[key].get("waiting"):
                    self.wait(key, str(items[key]["waiting"]))
                    self.blocked.pop(key, None)
                else:
                    self.begin(key, items[key], token)
            for key in self.waits.keys() - wanted:
                self.waits.pop(key)
            for key in self.blocked.keys() - wanted:
                self.blocked.pop(key)

    def stop(self, key: str) -> None:
        self.running.pop(key).shutdown()
        self.held.pop(key, None)
        self.config.engine_gpus.pop(key, None)

    def changed(self, key: str, item: dict[str, Any]) -> bool:
        gpu = item.get("gpu")
        return bool(gpu) and not item.get("waiting") and gpu != self.config.engine_gpus.get(key)

    def relaunched(self, key: str, item: dict[str, Any]) -> bool:
        if not self.changed(key, item):
            return False
        running = self.config.engine_gpus.get(key)
        return running is None or launch_of(Grant.from_dict(item["gpu"])) != launch_of(Grant.from_dict(running))

    def stop_all(self) -> None:
        with self.lock:
            running, self.running, self.held = self.running, {}, {}
        for key, supervisor in running.items():
            supervisor.shutdown()
            self.config.engine_gpus.pop(key, None)
            self.say(f"Engine for {engine_label(key)} stopped")
        with self.lock:
            self.reap()
        if self.socket is not None:
            self.socket.stop()
            self.socket = None
