import argparse
import contextlib
import ipaddress
import json
import os
import platform
import secrets
import signal
import socket
import sys
import textwrap
import threading
import time
import uuid
import webbrowser
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import uvicorn

from minibrain.cli_output import (
    SUMMARIES,
    HelpScreen,
    ProgressLine,
    about,
    print_help,
    quiet_lifecycle,
    say,
    size_text,
    start_line,
    version_line,
)
from minibrain.coordinator_link import GATEWAY_KEY_ENV
from minibrain.releases import VERSION_REFUSED, refusal
from minibrain.supervise import Supervisor, python_module
from minibrain.wording import plural

COMMAND_LINE = "command line"
DEFAULT_URL = "http://127.0.0.1:8000"
MPS_FALLBACK_ENV = "PYTORCH_ENABLE_MPS_FALLBACK"
PLAIN_LOAD_ENV = "HF_DEACTIVATE_ASYNC_LOAD"
STARTUP_FAILURE = 3
REPEAT_SIGNAL_SECONDS = 2.0
RULE = "-" * 78
RULE_TEXT = len(RULE) - 4
LOCAL_ADMIN = "No way in through single sign-on? minibrain admin create adds a local admin."
JOIN_KEY_ENV = "MINIBRAIN_JOIN_TOKEN"
CLI = python_module("minibrain.cli")
REFUSED_STATUSES = (401, 403, VERSION_REFUSED)
LISTEN_HELP = "interface to listen on (default %(default)s)"
PORT_HELP = "port to listen on (default %(default)s)"
ENGINE_DESCRIPTION = "Serve one model; the worker starts this for each engine it runs"
ENGINES = ["auto", "sglang", "vllm", "mlx", "transformers", "llamacpp"]
DEFAULT_ENGINE_PORTS = "8300-8399"
SIGNAL_POLL_SECONDS = 0.5
ZONE_HELP = "the zone this machine is in, such as eu-west-1a: copies spread across zones and gateways prefer their own"
COORDINATOR_HELP = "the coordinator's address (default %(default)s)"
DEVICE_PREFIX = "device="

if TYPE_CHECKING:
    from types import FrameType

    import httpx

    from minibrain.auth.first_run import FirstRun
    from minibrain.backup.archive import Manifest
    from minibrain.models.hardware import NodeReport
    from minibrain.registry.audit_chain import ChainReport
    from minibrain.settings import Settings

WORKER_KINDS_HELP = "train eval judge export general"


def advertised_url(host: str, port: int) -> str:
    try:
        found = ipaddress.ip_address(host)
    except ValueError:
        return f"http://{host}:{port}"
    if found.is_unspecified:
        return f"http://{socket.gethostname()}:{port}"
    return f"http://[{host}]:{port}" if found.version == 6 else f"http://{host}:{port}"


def local_url(host: str, port: int) -> str:
    try:
        unspecified = ipaddress.ip_address(host).is_unspecified
    except ValueError:
        unspecified = False
    return f"http://{'127.0.0.1' if unspecified else host}:{port}"


def banner(lines: list[str]) -> str:
    return "\n".join(["", RULE, *(f"  {line}" if line else "" for line in lines), RULE, ""])


def setup_banner(link: str, note: str | None = None) -> str:
    lines = ["minibrain has no admin account yet. Create it with this one-time setup link:", "", f"  {link}"]
    return banner([*lines, "", note] if note else lines)


def sso_banner(way_in: str, base: str) -> str:
    told = textwrap.wrap(f"minibrain has no admin account yet, and needs no setup link: {way_in}", RULE_TEXT)
    return banner([*told, "", f"  {base}", "", LOCAL_ADMIN])


def desktop_session() -> bool:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    if any(os.environ.get(name) for name in ("CI", "SSH_CONNECTION", "SSH_TTY", "container")):
        return False
    if Path("/.dockerenv").exists():
        return False
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True


def first_start(settings: "Settings") -> "FirstRun":
    from minibrain.auth.config import load_auth
    from minibrain.auth.first_run import FirstRunError, prepare
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.leader import starting_alone
    from minibrain.registry.db import close_sessions, make_sessions
    from minibrain.shared_secrets import adopt

    with starting_alone(settings.database_url):
        migrate_safely(settings)
        sessions = make_sessions(settings.database_url)
        try:
            adopt(settings, sessions)
            with sessions() as session:
                return prepare(session, load_auth(), os.environ)
        except FirstRunError as error:
            raise SystemExit(str(error)) from error
        finally:
            close_sessions(sessions)


def wait_started(server: uvicorn.Server) -> bool:
    while not server.started:
        time.sleep(0.1)
    return True


def say_started(server: uvicorn.Server, line: str) -> None:
    wait_started(server)
    say(line)


OFFLINE_NOTICE = (
    "Offline (MINIBRAIN_OFFLINE=1): no outbound calls, so model downloads, catalogue sync, adding from Hugging Face, "
    "reference models and usage statistics are off"
)


def notice_at_start(settings: "Settings") -> str | None:
    from minibrain.models.hub import offline
    from minibrain.registry.db import close_sessions, make_sessions
    from minibrain.telemetry.usage import start_notice

    if offline():
        return OFFLINE_NOTICE
    sessions = make_sessions(settings.database_url)
    try:
        return start_notice(sessions)
    finally:
        close_sessions(sessions)


def announce(
    ready: Callable[[], bool], found: "FirstRun", base: str, browser: bool, line: str, notice: str | None = None
) -> None:
    from minibrain.auth.first_run import ADMIN_EMAIL_ENV, setup_link
    from minibrain.product_feedback import THANKS

    if not ready():
        return
    say(line)
    if notice:
        say(notice)
    if found.token is not None:
        link = setup_link(base, found.token)
        print(setup_banner(link), flush=True)
        print(THANKS, flush=True)
        if browser:
            webbrowser.open(link)
    elif found.waiting:
        note = "Open the setup link printed when it first started, or run minibrain admin setup-link for a new one."
        print(f"\n{RULE}\n  minibrain has no admin account yet. {note}\n{RULE}\n", flush=True)
    elif found.admin is not None:
        print(f"Created the admin account {found.admin} from {ADMIN_EMAIL_ENV}.", flush=True)
        print(THANKS, flush=True)
    elif found.single_sign_on is not None:
        print(sso_banner(found.single_sign_on, base), flush=True)


def checked_config() -> None:
    from minibrain.provision import ConfigError, problems

    try:
        problems()
    except ConfigError as error:
        raise SystemExit(f"minibrain.yaml: {error}") from error


def serve(host: str, port: int, browser: bool) -> None:
    from minibrain.serve.engines import free_port
    from minibrain.settings import load_settings

    checked_config()
    settings = load_settings()
    found = first_start(settings)
    front = local_url(host, port)
    inner = free_port()
    first, *rest = serve_children(settings, host, port, inner)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    first.start()
    if answers(f"http://127.0.0.1:{inner}/readyz", stop):
        for child in rest:
            child.start()
    base = settings.ui_url or front
    line = start_line(f"serve on {base}", settings.home)
    opens = browser and desktop_session()
    ready = partial(answers, f"{front}/readyz", stop)
    notice = notice_at_start(settings)
    threading.Thread(target=announce, args=(ready, found, base, opens, line, notice), daemon=True).start()
    while not stop.wait(SIGNAL_POLL_SECONDS):
        continue
    say("minibrain: stopping…")
    for child in reversed([first, *rest]):
        child.shutdown()
    say("minibrain: stopped")


def serve_children(settings: "Settings", host: str, port: int, inner: int) -> list[Supervisor]:
    from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV
    from minibrain.settings import GATEWAY_URL_ENV

    coordinator_url = f"http://127.0.0.1:{inner}"
    env = os.environ | {FRONT_DOOR_KEY_ENV: secrets.token_urlsafe(32), GATEWAY_URL_ENV: local_url(host, port)}
    parent = ["--parent", str(os.getpid())]
    gateway = [*CLI, "gateway", "--coordinator-url", coordinator_url, "--host", host, "--port", str(port)]
    return [
        Supervisor("coordinator", [*CLI, "coordinator", "--host", "127.0.0.1", "--port", str(inner), *parent], env),
        Supervisor(
            "gateway", [*gateway, "--front-door", *parent], env | {GATEWAY_KEY_ENV: settings.secret("gateway_token")}
        ),
        Supervisor(
            "worker",
            [*CLI, "worker", "--api-url", coordinator_url, *parent],
            env | {JOIN_KEY_ENV: settings.secret("worker_token")},
        ),
    ]


def answers(url: str, stop: threading.Event) -> bool:
    import httpx

    while not stop.is_set():
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(url, timeout=2.0).status_code == 200:
                return True
        stop.wait(0.5)
    return False


def coordinator(host: str, port: int, parent: int | None) -> None:
    from minibrain.settings import LOCAL_SERVING_ENV, load_settings

    checked_config()
    if parent is None:
        os.environ.setdefault(LOCAL_SERVING_ENV, "0")
    settings = load_settings()
    config = uvicorn.Config(
        "minibrain.app:create_app",
        factory=True,
        host=host,
        port=port,
        proxy_headers=False,
        timeout_graceful_shutdown=10,
        access_log=parent is None,
    )
    quiet_lifecycle()
    server = QuietServer(config, partial(begin_stop, None), says=parent is None)
    if parent is None:
        found = first_start(settings)
        base = settings.ui_url or local_url(host, port)
        line = start_line(f"coordinator on {base}", settings.home)
        notice = notice_at_start(settings)
        ready = partial(wait_started, server)
        threading.Thread(target=announce, args=(ready, found, base, False, line, notice), daemon=True).start()
    else:
        watched = threading.Event()
        threading.Thread(target=watch_parent, args=(parent, watched, terminate_self), daemon=True).start()
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        raise SystemExit(STARTUP_FAILURE)
    if parent is None:
        print("minibrain: stopped", file=sys.stderr, flush=True)


class QuietServer(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, on_stop: Callable[[], None], says: bool = True) -> None:
        super().__init__(config)
        self.on_stop = on_stop
        self.says = says
        self.first_signal: float | None = None

    def handle_exit(self, sig: int, frame: "FrameType | None") -> None:
        now = time.monotonic()
        if self.first_signal is None:
            self.first_signal = now
            if self.says:
                print("minibrain: stopping…", file=sys.stderr, flush=True)
            self.on_stop()
        elif now - self.first_signal < REPEAT_SIGNAL_SECONDS:
            return
        super().handle_exit(sig, frame)


def begin_stop(worker: Supervisor | None) -> None:
    from minibrain.lifecycle import STOPPING

    STOPPING.set()
    if worker is not None:
        threading.Thread(target=worker.shutdown, daemon=True).start()


def exit_quietly(signum: int, frame: "FrameType | None") -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    raise SystemExit(0)


def watch_parent(parent: int | None, stop: threading.Event, on_orphan: Callable[[], None] | None = None) -> None:
    while parent is not None and not stop.wait(2.0):
        if os.getppid() != parent:
            stop.set()
            if on_orphan is not None:
                on_orphan()


def terminate_self() -> None:
    os.kill(os.getpid(), signal.SIGTERM)


def port_range(value: str) -> range:
    first, _, last = value.partition("-")
    try:
        found = range(int(first), int(last or first) + 1)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"{value} is not a port range such as {DEFAULT_ENGINE_PORTS}") from error
    if not found or found.start < 1 or found.stop > 65536:
        raise argparse.ArgumentTypeError(f"{value} is not a port range such as {DEFAULT_ENGINE_PORTS}")
    return found


def engine(args: argparse.Namespace) -> None:
    from minibrain.serve.engine_output import beat_forever

    if args.alive:
        threading.Thread(target=beat_forever, args=(Path(args.alive), threading.Event()), daemon=True).start()

    import httpx

    from minibrain.models.hardware import report
    from minibrain.models.machine_metrics import Sampler
    from minibrain.serve.engine import create_engine_app, engine_tls, prune_engines, remote_base
    from minibrain.serve.engine_socket import WORKER_URL, engine_client
    from minibrain.serve.host import ENGINE_KEY_ENV
    from minibrain.serve.tls import engine_server
    from minibrain.settings import load_settings

    token = os.environ.get(ENGINE_KEY_ENV)
    if not token:
        raise SystemExit(f"minibrain engine: workers start engines and set {ENGINE_KEY_ENV}; run minibrain worker")
    settings = load_settings()
    client = engine_client(args.socket)
    threading.Thread(target=watch_parent, args=(args.parent, threading.Event(), terminate_self), daemon=True).start()
    try:
        prune_engines(client, token, settings.home / "engines")
    except httpx.HTTPError:
        print("could not check this machine's model copies against the coordinator", flush=True)
    spec, fetch = remote_base(client, token, args.model, settings.home / "engines" / args.model / "weights")
    hardware = report()
    identity = args.identity or uuid.uuid4().hex
    secured = engine_tls(client, token, args.url, args.pool, hardware.host, identity, spec.key)
    app = create_engine_app(
        spec,
        WORKER_URL,
        token,
        settings.home / "engines" / spec.key,
        http=client,
        url=secured.url,
        pool=args.pool,
        node=hardware,
        requested=args.engine,
        fetch=fetch,
        sampler=Sampler(settings.home),
        identity=identity,
        tls=secured.serving,
        restart=terminate_self,
        refused=secured.refused,
        log_file=Path(args.log) if args.log else None,
    )
    engine_server(app, args.host, args.port, secured.serving).run()


def gateway(
    coordinator_url: str, host: str, port: int, front_door: bool, parent: int | None, zone: str | None = None
) -> None:
    from minibrain.auth.config import AuthConfigError
    from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV
    from minibrain.gateway.standalone import create_gateway_app
    from minibrain.settings import load_settings

    settings = load_settings()
    token = os.environ.get(GATEWAY_KEY_ENV) or settings.secret("gateway_token")
    key = os.environ.get(FRONT_DOOR_KEY_ENV) if front_door else None
    if front_door and not key:
        raise SystemExit(f"minibrain gateway: --front-door needs {FRONT_DOOR_KEY_ENV}; minibrain serve sets it")
    try:
        app = create_gateway_app(
            coordinator_url,
            token,
            settings.home / "gateway",
            concurrency=settings.gateway_concurrency,
            front_door=key,
            zone=zone,
            address=advertised_url(host, port),
        )
    except AuthConfigError as error:
        raise SystemExit(f"minibrain.yaml: {error}") from error
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, proxy_headers=False, access_log=parent is None))
    quiet_lifecycle()
    if parent is None:
        line = start_line(f"gateway on {local_url(host, port)} · coordinator {coordinator_url}", settings.home)
        threading.Thread(target=say_started, args=(server, line), daemon=True).start()
    else:
        watched = threading.Event()
        threading.Thread(target=watch_parent, args=(parent, watched, terminate_self), daemon=True).start()
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        raise SystemExit(STARTUP_FAILURE)
    if parent is None:
        say("minibrain: stopped")


def credentials(args: argparse.Namespace, settings: "Settings", stop: threading.Event) -> tuple[str, str, bool]:
    import httpx

    from minibrain.joining import JoinRefused, approval, save, saved
    from minibrain.models.hardware import LOCAL_POOL, report
    from minibrain.worker import unreachable_text

    given = os.environ.get(JOIN_KEY_ENV)
    if given:
        return given, args.pool or LOCAL_POOL, False
    held = saved(settings.home, args.api_url)
    if held is not None:
        if args.pool and args.pool != held.pool:
            print(f"This machine is approved for pool {held.pool}; ignoring --pool {args.pool}.", flush=True)
        return held.credential, held.pool, True
    local = (settings.home / "secrets" / "worker_token").exists() or os.environ.get("MINIBRAIN_WORKER_TOKEN")
    if args.pool in (None, LOCAL_POOL) and local:
        return settings.secret("worker_token"), LOCAL_POOL, False
    if args.pool == LOCAL_POOL:
        raise SystemExit(
            "minibrain worker: the local pool is the coordinator's own machine; name another pool with --pool"
        )
    hardware = report().as_dict()
    with httpx.Client(base_url=args.api_url, timeout=httpx.Timeout(30.0, connect=10.0)) as client:
        try:
            found = approval(client, args.api_url, platform.node(), hardware, args.pool, stop)
        except httpx.TransportError as error:
            raise SystemExit(f"minibrain worker: {unreachable_text(args.api_url, error)}") from error
        except (JoinRefused, httpx.HTTPError) as error:
            raise SystemExit(f"minibrain worker: {error}") from error
    if found is None:
        raise SystemExit(0)
    save(settings.home, found)
    return found.credential, found.pool, True


@dataclass(frozen=True)
class GpuChoice:
    jobs: int = 1
    devices: tuple[str, ...] = ()


def gpu_choice(value: str) -> GpuChoice:
    if value.startswith(DEVICE_PREFIX):
        devices = tuple(part.strip() for part in value.removeprefix(DEVICE_PREFIX).split(",") if part.strip())
        if not devices:
            raise argparse.ArgumentTypeError("device= needs the GPUs to use, such as device=0,1")
        return GpuChoice(devices=devices)
    try:
        jobs = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value} is neither a number of GPU jobs nor device=<ids>") from None
    if jobs < 0:
        raise argparse.ArgumentTypeError("the number of GPU jobs cannot be negative")
    return GpuChoice(jobs=jobs)


def choose_devices(choice: GpuChoice) -> None:
    from minibrain.models.hardware import VISIBLE_DEVICES

    if not choice.devices:
        return
    chosen = ",".join(choice.devices)
    current = os.environ.get(VISIBLE_DEVICES)
    if current is not None and current != chosen:
        raise SystemExit(
            f"minibrain worker: {VISIBLE_DEVICES}={current} already picks this worker's GPUs; "
            f"drop it or --gpus {DEVICE_PREFIX}{chosen}"
        )
    os.environ[VISIBLE_DEVICES] = chosen


def chosen_devices_found(choice: GpuChoice, hardware: "NodeReport") -> None:
    found = len(hardware.gpus) if hardware.accelerator == "cuda" else 0
    if not choice.devices or found == len(choice.devices):
        return
    raise SystemExit(
        f"minibrain worker: --gpus {DEVICE_PREFIX}{','.join(choice.devices)} found {found} of "
        f"{len(choice.devices)} NVIDIA GPUs on this machine ({hardware.accelerator_name}); "
        "check the ids with nvidia-smi"
    )


def refused_hint(status: int, approved: bool) -> str:
    if status != 401:
        return ""
    if approved:
        return "; this machine's approval is forgotten: run minibrain worker again to ask for a new one"
    if os.environ.get(JOIN_KEY_ENV):
        return f"; check {JOIN_KEY_ENV}: copy the pool's join token again, or rotate it in Infrastructure, Machines"
    return ""


def stopped_text(error: "httpx.HTTPStatusError", api_url: str, approved: bool) -> str:
    response = error.response
    if response.status_code in REFUSED_STATUSES:
        return (
            f"the coordinator refused this machine: {refusal(response)}{refused_hint(response.status_code, approved)}"
        )
    asked = f"{response.request.method} {response.request.url.path}"
    check = "; check that --coordinator is the coordinator's address" if response.status_code == 404 else ""
    return f"the coordinator at {api_url} answered {response.status_code} to {asked}: {refusal(response)}{check}"


def worker(args: argparse.Namespace) -> None:
    import httpx

    from minibrain.console import quiet
    from minibrain.joining import forget
    from minibrain.models.hardware import report
    from minibrain.models.machine_metrics import Sampler
    from minibrain.serve.host import AdvertiseError, EngineHost, advertise_address
    from minibrain.settings import load_settings
    from minibrain.worker import GPU_KINDS, CoordinatorClient, Worker, WorkerConfig

    api_url, kinds, gpus, parent = args.api_url, args.kinds, args.gpus, args.parent
    tell = say if parent is None else quiet
    choose_devices(gpus)
    settings = load_settings()
    stop = threading.Event()
    threading.Thread(target=watch_parent, args=(parent, stop), daemon=True).start()
    signal.signal(signal.SIGTERM, exit_quietly)
    signal.signal(signal.SIGINT, exit_quietly)
    tell(start_line("worker", settings.home))
    tell(f"Connecting to the coordinator at {api_url}…")
    token, pool, approved = credentials(args, settings, stop)
    hardware = report()
    chosen_devices_found(gpus, hardware)
    config = WorkerConfig(
        api_url=api_url,
        token=token,
        home=settings.home / "worker",
        kinds=kinds or [str(kind) for kind in GPU_KINDS],
        gpus=gpus.jobs,
        host=hardware.host,
        pool=pool,
        hardware=hardware.as_dict(),
        models=settings.home / "models" if parent is not None else None,
        prune=parent is None,
        sampler=Sampler(settings.home),
        serves=not args.no_serve,
        zone=args.zone,
        engine_ports=None if args.no_serve else len(args.engine_ports),
    )
    host = None
    if not args.no_serve:
        client = CoordinatorClient(config)
        client.stop = stop
        try:
            advertise = advertise_address(args.advertise, api_url, pool)
        except AdvertiseError as error:
            raise SystemExit(f"minibrain worker: {error}") from error
        host = EngineHost(
            config,
            client,
            advertise=advertise,
            bind=args.engine_bind,
            ports=args.engine_ports,
            engine=args.engine,
            say=tell,
        )
    try:
        Worker(config, say=tell, engines=host).run_forever(stop)
    except httpx.HTTPStatusError as error:
        if approved and error.response.status_code == 401:
            forget(settings.home)
        raise SystemExit(f"minibrain worker: {stopped_text(error, api_url, approved)}") from error
    finally:
        stop.set()
        if host is not None:
            host.stop_all()


def check_outbound(url: str) -> None:
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.policy import load as load_policy
    from minibrain.registry.db import make_sessions
    from minibrain.settings import load_settings

    settings = load_settings()
    migrate_safely(settings)
    with make_sessions(settings.database_url)() as session:
        load_policy(session).outbound(url)


def extensions(args: argparse.Namespace) -> None:
    import duckdb

    from minibrain.data import extensions as duck
    from minibrain.policy import PolicyError

    names = getattr(args, "names", None) or list(duck.PURPOSES)
    try:
        if args.action == "install":
            source = args.source or duck.repository() or duck.OFFICIAL
            if "://" in source:
                check_outbound(source)
            wanted = args.names or duck.bundled(source)
            if not wanted:
                raise SystemExit(f"{source} has no extensions for DuckDB {duck.engine_version()} on {duck.platform()}")
            done = duck.install(source, wanted)
            print(f"Installed {', '.join(done)} into {duck.directory()}")
        elif args.action == "download":
            check_outbound(args.source)
            platforms = args.platform or [duck.platform()]
            saved = duck.download(args.to, platforms, names, args.source, args.version)
            print(f"Saved {plural(len(saved), 'file')} under {args.to}")
            print(f"Install them on the server with: minibrain extensions install --from {args.to}")
            return
    except (PolicyError, duckdb.Error) as error:
        raise SystemExit(str(error)) from error
    print(f"DuckDB {duck.engine_version()} on {duck.platform()}, extensions in {duck.directory()}")
    for state in duck.status():
        print(f"  {state.name:<18} {'installed' if state.installed else 'missing':<10} {state.purpose}")


def chain_summary(report: "ChainReport") -> str:
    if report.broken is not None:
        found = f" (event {report.broken.event_id})" if report.broken.event_id is not None else ""
        verified = f" Verified up to seq {report.last_seq}." if report.events else ""
        more = len(report.breaks) - 1
        later = f" {more} more {'break' if more == 1 else 'breaks'} after it." if more > 0 else ""
        return f"Audit chain broken at seq {report.broken.seq}{found}: {report.broken.reason}.{verified}{later}"
    if report.events == 0:
        text = "Audit chain verified: no sealed events"
    else:
        text = f"Audit chain verified: {report.events} events, seq {report.first_seq} to {report.last_seq}"
    if report.anchor_seq:
        text += f", starting after the prune at seq {report.anchor_seq}"
    if report.pending == 1:
        text += ". 1 newer event is not sealed yet"
    elif report.pending:
        text += f". {report.pending} newer events are not sealed yet"
    return text + "."


def audit(args: argparse.Namespace) -> None:
    from minibrain.registry.audit_chain import verify, verify_records

    if args.file is not None:
        lines = args.file.read_text().splitlines()
        report = verify_records(json.loads(line) for line in lines if line.strip())
    else:
        from minibrain.backup.upgrade import migrate_safely
        from minibrain.registry.db import make_sessions
        from minibrain.settings import load_settings

        settings = load_settings()
        migrate_safely(settings)
        with make_sessions(settings.database_url)() as session:
            report = verify(session)
    if args.json:
        print(json.dumps(asdict(report) | {"verified": report.verified}, indent=2))
    else:
        print(chain_summary(report))
    if not report.verified:
        raise SystemExit(1)


def left_out(notes: list[str]) -> list[str]:
    return ["Not in the backup:", *(f"  - {note}" for note in notes)] if notes else []


def backup(args: argparse.Namespace) -> None:
    import sqlite3

    from sqlalchemy.exc import SQLAlchemyError

    from minibrain.backup.archive import DATABASE_LABELS, BackupError, Watch
    from minibrain.backup.create import Written, compressed, create_backup, default_name, key_line, opened_output
    from minibrain.policy import PolicyError
    from minibrain.provision import ConfigError
    from minibrain.settings import load_settings

    settings = load_settings()
    say(start_line("backup", settings.home))
    keys = args.with_master_key
    models = args.with_base_models
    output = None if args.output == "-" else Path(args.output or default_name()).expanduser()
    progress = ProgressLine(sys.stderr)
    watch = Watch(stage=progress.stage, moved=progress.moved)
    written: Written
    try:
        if output is None:
            written = create_backup(settings, sys.stdout.buffer, keys=keys, base_models=models, watch=watch)
            sys.stdout.buffer.flush()
        else:
            with opened_output(output) as sink:
                written = create_backup(
                    settings, sink, keys=keys, compress=compressed(output), base_models=models, watch=watch
                )
    except (BackupError, ConfigError, PolicyError, SQLAlchemyError, sqlite3.Error, OSError) as error:
        raise SystemExit(f"minibrain backup: {error}") from error
    finally:
        progress.close()
    manifest = written.manifest
    where = "standard output" if output is None else str(output)
    lines = [
        f"Backed up minibrain {manifest.minibrain} (schema {manifest.schema_revision}, "
        f"{DATABASE_LABELS[manifest.database]}): {plural(written.files, 'file')}, {size_text(written.size)}, "
        f"to {where}",
        *left_out(manifest.not_copied),
        key_line(manifest.master_key),
    ]
    print("\n".join(lines), file=sys.stderr if output is None else sys.stdout, flush=True)


NAMED_SECRETS = 3


def unopened_secrets(problems: list[str]) -> list[str]:
    from minibrain.wording import listed

    reasons: dict[str, list[str]] = {}
    for problem in problems:
        label, _, reason = problem.partition(": ")
        reasons.setdefault(reason, []).append(label)
    lines: list[str] = []
    for reason, labels in reasons.items():
        names = list(dict.fromkeys(labels))
        shown = f"{', '.join(names[:NAMED_SECRETS])} and others" if len(names) > NAMED_SECRETS else listed(names)
        lines += [f"  Not open: {shown}", f"  Reason: {reason}"]
    return lines


def key_left_behind(settings: "Settings", manifest: "Manifest") -> str | None:
    from minibrain.encryption.keys import key_file
    from minibrain.encryption.providers import LOCAL

    record = manifest.master_key
    if record.get("in_archive") or record.get("provider") != LOCAL or key_file(settings).path.is_file():
        return None
    return (
        f"  This backup was made without the master key: on the install that made it, it is {record.get('file')}. "
        "Copy it over, then run minibrain keys status."
    )


def restore(args: argparse.Namespace) -> None:
    import sqlite3

    from sqlalchemy.exc import SQLAlchemyError

    from minibrain.backup.archive import DATABASE_LABELS, BackupError, Watch
    from minibrain.backup.restore import Restored, check_restored, restore_backup
    from minibrain.encryption.envelope import EnvelopeError
    from minibrain.encryption.providers import KeyUnavailableError
    from minibrain.settings import load_settings

    settings = load_settings()
    say(start_line("restore", settings.home))
    progress = ProgressLine(sys.stderr)
    watch = Watch(stage=progress.stage, moved=progress.moved)
    restored: Restored
    try:
        if args.archive == "-":
            restored = restore_backup(settings, sys.stdin.buffer, replace=args.force, watch=watch)
        else:
            archive = Path(args.archive).expanduser()
            with archive.open("rb") as source:
                size = archive.stat().st_size
                restored = restore_backup(settings, source, replace=args.force, watch=watch, size=size)
    except (BackupError, SQLAlchemyError, sqlite3.Error, OSError) as error:
        raise SystemExit(f"minibrain restore: {error}") from error
    finally:
        progress.close()
    manifest = restored.manifest
    kind = DATABASE_LABELS[manifest.database]
    print(
        f"Restored the backup of minibrain {manifest.minibrain} from {manifest.created_at} "
        f"(schema {manifest.schema_revision}, {kind}): {plural(restored.files, 'file')} into {settings.home}"
    )
    for line in [*(f"Moved aside: {path}" for path in restored.aside), *left_out(manifest.not_copied)]:
        print(line, flush=True)
    if restored.trusted:
        print("The restored minibrain.yaml sets who and what this install trusts; check each line before starting it:")
        for line in restored.trusted:
            print(f"  {line}", flush=True)
    progress.stage("Checking the audit chain and the stored secrets")
    try:
        checked = restored.checked or check_restored(settings)
    except (SQLAlchemyError, sqlite3.Error, OSError, KeyUnavailableError, EnvelopeError) as error:
        raise SystemExit(f"minibrain restore: the backup is in place, but checking it failed: {error}") from error
    finally:
        progress.close()
    print(chain_summary(checked.chain))
    tally = checked.secrets
    print(f"Secrets: {tally.secrets} stored, {tally.secrets - tally.damaged} open with the master key")
    hint = key_left_behind(settings, manifest) if tally.problems else None
    for line in [*unopened_secrets(tally.problems), *([hint] if hint else [])]:
        print(line)
    if not checked.chain.verified or tally.problems:
        raise SystemExit(1)
    print("Start the coordinator with minibrain serve; minibrain keys status checks every file.")


def encryption_keys(args: argparse.Namespace) -> None:
    from minibrain.encryption.commands import run

    run(args)


def read_new_password(from_stdin: bool) -> str:
    import getpass

    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    first = getpass.getpass("Password (at least 12 characters): ")
    if getpass.getpass("Password again: ") != first:
        raise SystemExit("The passwords do not match")
    return first


def checked_password(from_stdin: bool) -> str:
    from minibrain.auth.passwords import PasswordError, check_strength

    password = read_new_password(from_stdin)
    try:
        check_strength(password)
    except PasswordError as error:
        raise SystemExit(str(error)) from error
    return password


def admin_create(args: argparse.Namespace) -> None:
    from minibrain.auth.accounts import AccountError, create_local
    from minibrain.auth.first_run import clear_setup_token
    from minibrain.auth.roles import Role
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.registry.db import make_sessions
    from minibrain.registry.models import AuditEvent
    from minibrain.registry.service import ConflictError
    from minibrain.settings import load_settings

    password = checked_password(args.password_stdin)
    settings = load_settings()
    migrate_safely(settings)
    with make_sessions(settings.database_url)() as session:
        try:
            user = create_local(session, args.email, args.name, Role.ADMIN, password)
        except (AccountError, ConflictError) as error:
            raise SystemExit(str(error)) from error
        detail = {"name": user.name, "role": Role.ADMIN.value, "source": "local", "via": COMMAND_LINE}
        session.add(AuditEvent(actor=COMMAND_LINE, action="account.create", target=user.subject, detail=detail))
        clear_setup_token(session)
        session.commit()
    print(f"Created the admin account {user.subject}. Sign in with it in the minibrain UI.")


def admin_reset_password(args: argparse.Namespace) -> None:
    from minibrain.auth.accounts import AccountError, find_local, normal_email, set_password
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.registry.db import make_sessions
    from minibrain.registry.models import AuditEvent
    from minibrain.settings import load_settings

    try:
        email = normal_email(args.email)
    except AccountError as error:
        raise SystemExit(str(error)) from error
    settings = load_settings()
    migrate_safely(settings)
    with make_sessions(settings.database_url)() as session:
        user = find_local(session, email)
        if user is None:
            raise SystemExit(f"{email} has no local account. minibrain admin create adds one.")
        set_password(session, user, checked_password(args.password_stdin))
        detail = {"via": COMMAND_LINE}
        session.add(AuditEvent(actor=COMMAND_LINE, action="account.password", target=user.subject, detail=detail))
        session.commit()
        disabled = user.disabled
    print(f"Set a new password for {email} and ended its sessions. Sign in with it in the minibrain UI.")
    if disabled:
        print("The account is turned off: another admin turns it back on under Settings, Accounts.")


def admin_setup_link(args: argparse.Namespace) -> None:
    from minibrain.auth.accounts import admins_exist
    from minibrain.auth.config import load_auth
    from minibrain.auth.first_run import issue_setup_token, setup_link, sso_admin, sso_way_in
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.registry.db import make_sessions
    from minibrain.settings import load_settings

    settings = load_settings()
    migrate_safely(settings)
    with make_sessions(settings.database_url)() as session:
        if admins_exist(session):
            raise SystemExit("This install already has an admin. Sign in, or run minibrain admin reset-password.")
        config = load_auth()
        if sso_admin(session, config):
            way_in = sso_way_in(config)
            raise SystemExit(f"minibrain needs no setup link: {way_in} {LOCAL_ADMIN}")
        token = issue_setup_token(session, COMMAND_LINE)
        session.commit()
    base = args.url or settings.ui_url or DEFAULT_URL
    print(setup_banner(setup_link(base, token), "Earlier setup links no longer work."))


def admin(args: argparse.Namespace) -> None:
    if args.action == "create":
        admin_create(args)
    elif args.action == "reset-password":
        admin_reset_password(args)
    else:
        admin_setup_link(args)


def version() -> None:
    from minibrain.upgrade import newer_notice

    print(version_line(), flush=True)
    notice = newer_notice()
    if notice:
        print(notice, flush=True)


def openapi(output: Path | None) -> None:
    from minibrain.app import create_app

    schema = json.dumps(create_app(background=False).openapi(), indent=2)
    if output is None:
        print(schema)
    else:
        output.write_text(schema + "\n")


def mcp(url: str | None) -> None:
    from minibrain.mcp import stdio

    key = os.environ.get(stdio.KEY_ENV, "").strip()
    if not key:
        sys.stderr.write(f"Set {stdio.KEY_ENV} to a minibrain API key with MCP access.\n")
        raise SystemExit(2)
    stdio.run(url or os.environ.get(stdio.URL_ENV, "").strip() or stdio.DEFAULT_URL, key)


def run_file(args: argparse.Namespace) -> None:
    import httpx

    from minibrain.mcp import stdio
    from minibrain.model_file.client import REFUSED, Run
    from minibrain.telemetry.trace import TRACEPARENT, hop

    key = os.environ.get(stdio.KEY_ENV, "").strip()
    if not key:
        sys.stderr.write(f"Set {stdio.KEY_ENV} to a minibrain API key with Builder access.\n")
        raise SystemExit(REFUSED)
    url = (args.url or os.environ.get(stdio.URL_ENV, "").strip() or stdio.DEFAULT_URL).rstrip("/")
    trace = hop(None)
    headers = {"Authorization": f"Bearer {key}", TRACEPARENT: trace.header()}
    with httpx.Client(base_url=url, headers=headers, timeout=httpx.Timeout(300.0, connect=10.0)) as http:
        say = partial(print, flush=True)
        found = Run(http, say, poll=args.poll, timeout=args.timeout, breaking=args.breaking, trace_id=trace.trace_id)
        code = found.file(args.file)
    raise SystemExit(code)


def config_check(file: Path | None) -> None:
    from minibrain.policy import config_path
    from minibrain.provision import ConfigError, problems

    if file is not None:
        os.environ["MINIBRAIN_CONFIG"] = str(file)
    path = config_path()
    if not path.is_file():
        if file is not None:
            raise SystemExit(f"No file at {path}")
        print(f"No minibrain.yaml at {path}: every setting comes from the UI and the environment")
        return
    try:
        warnings = problems()
    except ConfigError as error:
        raise SystemExit(f"{path}: {error}") from error
    for warning in warnings:
        print(f"Warning   {warning}")
    count = f"{len(warnings)} warning{'' if len(warnings) == 1 else 's'}"
    print(f"{path} is valid{f', with {count}' if warnings else ''}")


def config_command(args: argparse.Namespace) -> None:
    if args.action == "check":
        config_check(args.file)
        return
    from minibrain.backup.upgrade import migrate_safely
    from minibrain.config_export import export, render
    from minibrain.registry.db import make_sessions
    from minibrain.settings import load_settings

    checked_config()
    settings = load_settings()
    migrate_safely(settings)
    with make_sessions(settings.database_url)() as session:
        text = render(*export(session, settings))
    if args.output is None:
        print(text, end="")
    else:
        args.output.write_text(text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="minibrain", usage="minibrain <command> [options]", add_help=False)
    parser.add_argument("-h", "--help", action=HelpScreen, nargs=0, default=argparse.SUPPRESS)
    parser.add_argument("-V", "--version", action="version", version=version_line())
    commands = parser.add_subparsers(dest="command", metavar="<command>", prog="minibrain")
    help_command = commands.add_parser("help", description="List every command, or show one command's options")
    help_command.add_argument("topic", nargs="?", choices=list(SUMMARIES), metavar="command")
    serve_command = commands.add_parser("serve", **about("serve"))
    serve_command.add_argument(
        "--host",
        default="127.0.0.1",
        help="interface to listen on; 0.0.0.0 lets other machines in (default %(default)s)",
    )
    serve_command.add_argument("--port", type=int, default=8000, help=PORT_HELP)
    serve_command.add_argument(
        "--no-browser", action="store_true", help="do not open the setup link in a browser on first start"
    )
    coordinator_command = commands.add_parser("coordinator", **about("coordinator"))
    coordinator_command.add_argument(
        "--host",
        default="127.0.0.1",
        help="interface to listen on; 0.0.0.0 lets other machines in (default %(default)s)",
    )
    coordinator_command.add_argument("--port", type=int, default=8000, help=PORT_HELP)
    coordinator_command.add_argument("--parent", type=int, default=None, help=argparse.SUPPRESS)
    worker_command = commands.add_parser("worker", **about("worker"))
    worker_command.add_argument(
        "--coordinator",
        "--api-url",
        dest="api_url",
        metavar="URL",
        default=DEFAULT_URL,
        help="address of the coordinator (default %(default)s)",
    )
    worker_command.add_argument(
        "--kinds", nargs="*", default=None, help=f"job kinds to claim (default: {WORKER_KINDS_HELP})"
    )
    worker_command.add_argument(
        "--gpus",
        type=gpu_choice,
        default=GpuChoice(),
        metavar="N|device=IDS",
        help="GPU jobs at once (default 1), or device=0,1 to use only those NVIDIA GPUs",
    )
    worker_command.add_argument(
        "--pool",
        default=None,
        help="compute pool this machine joins; with no MINIBRAIN_JOIN_TOKEN an admin approves it and may pick another",
    )
    worker_command.add_argument(
        "--advertise",
        default=None,
        help="address gateways reach this machine's engines at (default: its name, or the address that "
        "reaches the coordinator "
        "when the name resolves to loopback)",
    )
    worker_command.add_argument(
        "--engine-bind", default=None, help="interface engines listen on (default: the --advertise address)"
    )
    worker_command.add_argument(
        "--no-serve", action="store_true", help="run jobs only; never start engines for models deployed to the pool"
    )
    worker_command.add_argument("--zone", default=None, help=ZONE_HELP)
    worker_command.add_argument(
        "--engine-ports",
        type=port_range,
        default=DEFAULT_ENGINE_PORTS,
        metavar="FIRST-LAST",
        help="ports engines listen on, one per engine (default %(default)s)",
    )
    worker_command.add_argument(
        "--engine",
        default="auto",
        choices=ENGINES,
        help="serving engine for every engine this worker starts (default %(default)s: from the hardware and weights)",
    )
    worker_command.add_argument("--parent", type=int, default=None, help=argparse.SUPPRESS)
    gateway_command = commands.add_parser("gateway", **about("gateway"))
    gateway_command.add_argument("--coordinator-url", default=DEFAULT_URL, help=COORDINATOR_HELP)
    gateway_command.add_argument("--host", default="127.0.0.1", help=LISTEN_HELP)
    gateway_command.add_argument("--port", type=int, default=8100, help=PORT_HELP)
    gateway_command.add_argument("--zone", default=None, help=ZONE_HELP)
    gateway_command.add_argument("--front-door", action="store_true", help=argparse.SUPPRESS)
    gateway_command.add_argument("--parent", type=int, default=None, help=argparse.SUPPRESS)
    engine_command = commands.add_parser("engine", description=ENGINE_DESCRIPTION)
    engine_command.add_argument("--model", required=True, help="model key, as shown on the Models page")
    engine_command.add_argument("--socket", required=True, help="the worker's engine socket")
    engine_command.add_argument("--pool", default="local", help="compute pool this machine joins")
    engine_command.add_argument("--host", default="127.0.0.1", help=LISTEN_HELP)
    engine_command.add_argument("--port", type=int, required=True, help=PORT_HELP)
    engine_command.add_argument("--url", required=True, help="address gateways use to reach this engine")
    engine_command.add_argument("--engine", default="auto", choices=ENGINES, help="serving engine")
    engine_command.add_argument("--parent", type=int, required=True, help=argparse.SUPPRESS)
    engine_command.add_argument("--identity", default=None, help=argparse.SUPPRESS)
    engine_command.add_argument("--log", default=None, help=argparse.SUPPRESS)
    engine_command.add_argument("--alive", default=None, help=argparse.SUPPRESS)
    check_command = commands.add_parser("check", **about("check"))
    check_command.add_argument("--json", action="store_true", help="print the result as JSON")
    commands.add_parser("version", **about("version"))
    extensions_command = commands.add_parser("extensions", **about("extensions"))
    actions = extensions_command.add_subparsers(dest="action")
    actions.add_parser("status", help="show which extensions are installed")
    install_command = actions.add_parser(
        "install", help="install from DuckDB's repository, an internal mirror or a local folder"
    )
    install_command.add_argument(
        "--from",
        dest="source",
        default=None,
        help="folder or mirror URL; defaults to MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY, then extensions.duckdb.org",
    )
    install_command.add_argument("names", nargs="*")
    download_command = actions.add_parser("download", help="save extensions to a folder on a connected machine")
    download_command.add_argument("--to", type=Path, required=True)
    download_command.add_argument("--platform", action="append", default=None, help="for example linux_amd64")
    download_command.add_argument("--from", dest="source", default="https://extensions.duckdb.org")
    download_command.add_argument("--version", default=None, help="DuckDB version, such as v2.0.0")
    download_command.add_argument("names", nargs="*")
    audit_command = commands.add_parser("audit", **about("audit"))
    audit_actions = audit_command.add_subparsers(dest="action", metavar="<action>", title="actions")
    verify_command = audit_actions.add_parser("verify", help="walk the chain and report the first break")
    verify_command.add_argument("--file", type=Path, default=None, help="a full JSONL export instead of the database")
    verify_command.add_argument("--json", action="store_true", help="print the report as JSON")
    keys_command = commands.add_parser("keys", **about("keys"))
    keys_actions = keys_command.add_subparsers(dest="action", metavar="<action>", title="actions")
    keys_status = keys_actions.add_parser("status", help="show the key provider, key versions and what files use")
    keys_status.add_argument("--json", action="store_true", help="print the report as JSON")
    keys_rotate = keys_actions.add_parser("rotate", help="make a new master key version and re-wrap every data key")
    keys_rotate.add_argument("--retire-now", action="store_true", help="drop old local keys now; no server running")
    keys_actions.add_parser("encrypt-existing", help="encrypt files written before encryption at rest, in place")
    admin_command = commands.add_parser("admin", **about("admin"))
    admin_actions = admin_command.add_subparsers(dest="action", metavar="<action>", title="actions")
    create_command = admin_actions.add_parser("create", help="create an admin account with a password")
    create_command.add_argument("--email", required=True)
    create_command.add_argument("--name", default="")
    create_command.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    reset_command = admin_actions.add_parser(
        "reset-password", help="set a new password for a local account, unlock it and end its sessions"
    )
    reset_command.add_argument("--email", required=True)
    reset_command.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    link_command = admin_actions.add_parser(
        "setup-link", help="print a new one-time link that creates the first admin; earlier links stop working"
    )
    link_command.add_argument("--url", default=None, help=f"address people open minibrain at (default {DEFAULT_URL})")
    config_parser = commands.add_parser("config", **about("config"))
    config_actions = config_parser.add_subparsers(dest="action", metavar="<action>", title="actions")
    export_command = config_actions.add_parser(
        "export", help="print the effective settings as minibrain.yaml, with secrets named but never included"
    )
    export_command.add_argument("--output", type=Path, default=None)
    check_config_command = config_actions.add_parser(
        "check", help="check a minibrain.yaml the way the coordinator does at start, before you deploy it"
    )
    check_config_command.add_argument(
        "file", type=Path, nargs="?", default=None, help="the file to check; defaults to the one this install reads"
    )
    run_command = commands.add_parser("run", **about("run"))
    run_command.add_argument("file", type=Path, help="the model's file, such as models/support-triage/model.yaml")
    run_command.add_argument(
        "--url", default=None, help="the coordinator's address; MINIBRAIN_URL or http://127.0.0.1:8000"
    )
    run_command.add_argument(
        "--breaking", action="store_true", help="confirm an answer format that removes what apps rely on"
    )
    run_command.add_argument("--timeout", type=float, default=None, help="stop waiting after this many seconds")
    run_command.add_argument("--poll", type=float, default=10.0, help="seconds between checks (default %(default)s)")
    backup_command = commands.add_parser("backup", **about("backup"))
    backup_command.add_argument(
        "--output", default=None, help="file to write, or - for standard output (default minibrain-backup-<time>.tar)"
    )
    backup_command.add_argument(
        "--with-master-key",
        action="store_true",
        help="also put the local master key in the archive (by default it stays out: keep it apart and put it back)",
    )
    backup_command.add_argument(
        "--with-base-models",
        action="store_true",
        help="also copy downloaded base models (large; by default they are downloaded again after a restore)",
    )
    restore_command = commands.add_parser("restore", **about("restore"))
    restore_command.add_argument("archive", help="the archive minibrain backup wrote, or - for standard input")
    restore_command.add_argument(
        "--force", action="store_true", help="restore over existing data, moving it aside (Postgres: dropping it)"
    )
    upgrade_command = commands.add_parser("upgrade", **about("upgrade"))
    upgrade_command.add_argument(
        "--check", action="store_true", help="install nothing: list the newer releases and their highlights"
    )
    upgrade_command.add_argument(
        "--version", default=None, help="the release to install, such as 0.3.0 (default: the latest)"
    )
    upgrade_command.add_argument(
        "--from",
        dest="source",
        type=Path,
        default=None,
        help="a folder of wheels carried across, for an install with no network",
    )
    uninstall_command = commands.add_parser("uninstall", **about("uninstall"))
    data_choice = uninstall_command.add_mutually_exclusive_group()
    data_choice.add_argument("--delete-data", action="store_true", help="delete the data folder without asking")
    data_choice.add_argument("--keep-data", action="store_true", help="keep the data folder without asking")
    openapi_command = commands.add_parser("openapi", **about("openapi"))
    openapi_command.add_argument("--output", type=Path, default=None)
    mcp_command = commands.add_parser("mcp", **about("mcp"))
    mcp_command.add_argument(
        "--url", default=None, help="the coordinator's address; MINIBRAIN_URL or http://127.0.0.1:8000"
    )
    return parser


ACTION_COMMANDS = ("audit", "keys", "admin", "config")


def prepare_mac() -> None:
    os.environ.setdefault(MPS_FALLBACK_ENV, "1")
    if sys.platform == "darwin":
        os.environ.setdefault(PLAIN_LOAD_ENV, "1")


def main() -> None:
    from minibrain.backup.upgrade import UpgradeBackupError

    prepare_mac()
    parser = build_parser()
    args = parser.parse_args()
    try:
        dispatch(parser, args)
    except UpgradeBackupError as error:
        raise SystemExit(str(error)) from error


def dispatch(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.command in ACTION_COMMANDS and args.action is None:
        parser.parse_args([args.command, "--help"])
    if args.command is None or (args.command == "help" and args.topic is None):
        print_help()
    elif args.command == "help":
        parser.parse_args([args.topic, "--help"])
    elif args.command == "serve":
        serve(args.host, args.port, not args.no_browser)
    elif args.command == "coordinator":
        coordinator(args.host, args.port, args.parent)
    elif args.command == "worker":
        worker(args)
    elif args.command == "gateway":
        gateway(args.coordinator_url, args.host, args.port, args.front_door, args.parent, args.zone)
    elif args.command == "engine":
        engine(args)
    elif args.command == "check":
        from minibrain.check import check_command

        raise SystemExit(check_command(args.json))
    elif args.command == "version":
        version()
    elif args.command == "upgrade":
        from minibrain.upgrade import upgrade_command

        raise SystemExit(upgrade_command(args.version, args.source, args.check))
    elif args.command == "uninstall":
        from minibrain.uninstall import uninstall_command

        raise SystemExit(uninstall_command(args.delete_data, args.keep_data))
    elif args.command == "extensions":
        extensions(args)
    elif args.command == "keys":
        encryption_keys(args)
    elif args.command == "audit":
        audit(args)
    elif args.command == "admin":
        admin(args)
    elif args.command == "config":
        config_command(args)
    elif args.command == "mcp":
        mcp(args.url)
    elif args.command == "run":
        run_file(args)
    elif args.command == "backup":
        backup(args)
    elif args.command == "restore":
        restore(args)
    elif args.command == "openapi":
        openapi(args.output)


if __name__ == "__main__":
    main()
