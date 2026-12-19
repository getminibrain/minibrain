import argparse
import json
import math
import os
import platform
import re
import secrets
import shutil
import socket
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any, NamedTuple

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.app import create_app
from minibrain.auth import throttle
from minibrain.auth.first_run import setup_link
from minibrain.cli import first_start
from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV
from minibrain.gateway.standalone import create_gateway_app
from minibrain.jobs.device_time import device_time
from minibrain.ml.completion import Completion
from minibrain.models import on_demand
from minibrain.models.deployments import deployed_rows, served_base, served_name, serving_pool
from minibrain.models.hardware import LOCAL_POOL, NodeReport, report
from minibrain.models.machine_metrics import MachineSample, Sampler
from minibrain.registry.compute import ACTIVE, EngineReport, record_engine
from minibrain.registry.models import Deployment, Job, JobKind, JobStatus, Node, RequestLog, now
from minibrain.retrieval.embedders import SHARED, EmbedderSpec
from minibrain.retrieval.search import query_terms
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.engines import free_port
from minibrain.settings import load_settings
from minibrain.tasks.sources import SENTENCE, Source, passages_in
from minibrain.worker import MODULES, Worker, WorkerConfig
from tests.fake_embedder import FakeEmbedder

REPO_ROOT = Path(__file__).resolve().parent.parent
FAKE_JOBS = "scripts.e2e_jobs"
FAKE_KINDS = (JobKind.DOWNLOAD, JobKind.TRAIN, JobKind.EVAL, JobKind.GENERAL)
LINK_FILE = "setup-link"
HOME_FOLDER = "home"
ENV_PREFIX = "MINIBRAIN_"
WORD = re.compile(r"[a-z0-9]+")
CITED_SENTENCES = 2
PARAGRAPH = re.compile(r"\n\s*\n")
NOT_PROSE = ("#", "-", "|")
QUEUED_SECONDS = 4
ANSWER_SECONDS = 0.06
SECONDS_PER_CHARACTER = 0.0015
ENGINE_SECONDS = 5.0
ENGINE = "sglang"
BUSY_HOURS_SWING = 0.12
COORDINATOR_START_SECONDS = 60.0
E2E_ROOM = "Placement needed its GPUs for another model"


class DiskUsage(NamedTuple):
    total: int
    used: int
    free: int


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="minibrain for the browser end-to-end test: fake serving and jobs")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--state", type=Path, required=True, help="folder for the install and the setup link")
    parser.add_argument("--web-dist", type=Path, required=True, help="the built web UI")
    parser.add_argument(
        "--machine",
        type=Path,
        help="JSON with the host, hardware, metrics and disk this machine reports instead of its own",
    )
    return parser.parse_args()


def fresh_install(state: Path, base: str, web_dist: Path) -> Path:
    home = state / HOME_FOLDER
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    for name in [name for name in os.environ if name.startswith(ENV_PREFIX)]:
        del os.environ[name]
    os.environ |= {
        "MINIBRAIN_HOME": str(home),
        "MINIBRAIN_WEB_DIST": str(web_dist.resolve()),
        "MINIBRAIN_HF_ENDPOINT": f"{base}/e2e-hub",
        "MINIBRAIN_TELEMETRY": "0",
        "PYTHONPATH": os.pathsep.join(filter(None, [str(REPO_ROOT), os.environ.get("PYTHONPATH")])),
    }
    return home


def picked_label(choices: tuple[str, ...], message: str) -> str:
    words = set(WORD.findall(message.lower()))
    return next((choice for choice in choices if words & set(WORD.findall(choice.lower()))), choices[0])


def given_sources(messages: list[dict[str, Any]]) -> tuple[Source, ...]:
    found = (passages_in(str(message.get("content") or ""))[1] for message in reversed(messages))
    return next((sources for sources in found if sources), ())


def sentences(text: str) -> list[str]:
    paragraphs = [" ".join(part.split()) for part in PARAGRAPH.split(text)]
    prose = [part for part in paragraphs if part and not part.startswith(NOT_PROSE)]
    return [sentence for part in prose for sentence in SENTENCE.split(part) if sentence]


def cited_answer(question: str, sources: tuple[Source, ...]) -> str:
    asked = set(query_terms(question))
    found = [(source.number, sentence) for source in sources for sentence in sentences(source.text)]
    best = sorted(found, key=lambda item: (-len(asked & set(query_terms(item[1]))), item[0]))[:CITED_SENTENCES]
    return " ".join(
        f"{sentence.rstrip('.')} [{number}]." for number, sentence in sorted(best, key=lambda item: item[0])
    )


class FakeServing:
    def complete(self, request: CompletionRequest) -> Completion:
        message = str(request.messages[-1].get("content") or "") if request.messages else ""
        choices = request.decoding_choices()
        question, _ = passages_in(message)
        sources = given_sources(request.messages or [])
        if choices:
            text = picked_label(choices, message)
        elif sources:
            text = cited_answer(question, sources)
        else:
            text = f"Answer to: {message}"
        seconds = ANSWER_SECONDS + SECONDS_PER_CHARACTER * len(text)
        time.sleep(seconds)
        return Completion(text=text, prompt_tokens=44, completion_tokens=3, stopped=True, seconds=seconds)

    def status(self) -> list[dict[str, Any]]:
        return []


def pose_as(machine: dict[str, Any]) -> NodeReport:
    host = str(machine["host"])
    sample = MachineSample.model_validate(machine["metrics"])
    disk = DiskUsage(**machine["disk"])
    platform.node = lambda: host
    socket.gethostname = lambda: host
    socket.getfqdn = lambda _name="": host

    def measured(self: Sampler) -> MachineSample:
        return sample

    Sampler.sample = measured
    shutil.disk_usage = lambda _path: disk
    return NodeReport.from_dict(machine["hardware"] | {"host": host, "versions": report().versions})


def this_machine(machine: Path | None) -> NodeReport:
    return pose_as(json.loads(machine.read_text())) if machine is not None else report()


def fake_embeddings() -> None:
    embedder = FakeEmbedder()

    def factory(_spec: EmbedderSpec) -> FakeEmbedder:
        return embedder

    SHARED.factory = factory


def deployed_places(session: Session) -> list[tuple[str, str]]:
    found = deployed_rows(session)
    return sorted({(served_base(row), serving_pool(item)) for row, item in found if item.unloaded_at is None})


class OnDemandBody(BaseModel):
    model: str


def on_demand_hooks(app: FastAPI) -> None:
    def deployment_of(session: Session, name: str) -> Deployment:
        found = next(item for row, item in deployed_rows(session) if served_name(row) == name)
        for _, item in deployed_rows(session):
            if on_demand.place_of(item) == on_demand.place_of(found):
                item.gpu_class = on_demand.ON_DEMAND
        return found

    @app.post("/e2e/unload", status_code=204, include_in_schema=False)
    def unloaded(body: OnDemandBody) -> None:
        with app.state.sessions() as session:
            on_demand.unload(session, on_demand.place_of(deployment_of(session, body.model)), E2E_ROOM)
            session.commit()

    @app.post("/e2e/load", status_code=204, include_in_schema=False)
    def loaded(body: OnDemandBody) -> None:
        with app.state.sessions() as session:
            key, pool = on_demand.place_of(deployment_of(session, body.model))
            on_demand.load(session, key, pool)
            session.commit()


def engine_host(session: Session, pool: str, local_host: str) -> str | None:
    if pool == LOCAL_POOL:
        return local_host
    machines = select(Node.host).where(Node.pool == pool, Node.state == ACTIVE).order_by(Node.host)
    return session.scalar(machines.limit(1))


def serve_deployed(sessions: sessionmaker[Session], local_host: str, stop: threading.Event) -> None:
    while True:
        with sessions() as session:
            for base, pool in deployed_places(session):
                host = engine_host(session, pool, local_host)
                if host is None:
                    continue
                engine = EngineReport(
                    id=f"e2e-{pool}-{base}",
                    pool=pool,
                    host=host,
                    url=f"http://{host}:30000",
                    base_model=base,
                    engine=ENGINE,
                    state="ready",
                    managed=True,
                )
                record_engine(session, engine)
            session.commit()
        if stop.wait(ENGINE_SECONDS):
            return


class Backdate(BaseModel):
    hours: float = Field(gt=0, le=720)


def busy_share(position: float) -> float:
    return position - BUSY_HOURS_SWING * math.sin(2 * math.pi * position) / (2 * math.pi)


def spread_requests(session: Session, window: timedelta) -> None:
    rows = list(session.scalars(select(RequestLog).order_by(RequestLog.id)))
    end = now()
    for index, row in enumerate(rows):
        row.at = end - window * (1 - busy_share((index + 1) / len(rows)))


def stretch_training(session: Session) -> None:
    done = select(Job).where(Job.kind == JobKind.TRAIN, Job.status == JobStatus.SUCCEEDED)
    for job in session.scalars(done):
        summary = (job.result or {}).get("summary") or {}
        took = summary.get("train_seconds")
        if job.finished_at is None or not isinstance(took, int | float):
            continue
        started = job.finished_at - timedelta(seconds=took)
        job.started_at = started
        job.created_at = job.run_after = started - timedelta(seconds=QUEUED_SECONDS)
        for attempt in job.attempts:
            attempt.started_at = started
        if job.version is not None:
            job.version.device_time = device_time(summary, took)


def backdate(app: FastAPI, gateway: FastAPI) -> None:
    @app.post("/e2e/backdate", status_code=204, include_in_schema=False)
    def backdated(body: Backdate) -> None:
        gateway.state.request_logs.flush()
        app.state.request_logs.flush()
        with app.state.sessions() as session:
            spread_requests(session, timedelta(hours=body.hours))
            stretch_training(session)
            session.commit()


def start_worker(base: str, home: Path, token: str, node: NodeReport, stop: threading.Event) -> None:
    config = WorkerConfig(
        api_url=base,
        token=token,
        home=home / "worker",
        kinds=[str(kind) for kind in FAKE_KINDS],
        host=node.host,
        hardware=node.as_dict(),
        models=home / "models",
        prune=False,
    )
    worker = Worker(config, modules={str(kind): FAKE_JOBS for kind in FAKE_KINDS})
    threading.Thread(target=worker.run_forever, args=(stop,), daemon=True).start()


SUITE_SIGN_INS = 1000


def main() -> None:
    args = arguments()
    base = f"http://127.0.0.1:{args.port}"
    node = this_machine(args.machine)
    throttle.ADDRESS_LIMIT = SUITE_SIGN_INS
    fake_embeddings()
    home = fresh_install(args.state, base, args.web_dist)
    settings = load_settings()
    found = first_start(settings)
    if found.token is None:
        raise SystemExit("the fresh install has no setup link")
    (args.state / LINK_FILE).write_text(setup_link(base, found.token))
    key = secrets.token_urlsafe(32)
    os.environ[FRONT_DOOR_KEY_ENV] = key
    inner_port = free_port()
    inner = f"http://127.0.0.1:{inner_port}"
    app = create_app(settings=settings, backend=FakeServing())
    app.state.node = node
    app.state.jobs.worker.modules = MODULES | {str(kind): FAKE_JOBS for kind in FAKE_KINDS}
    gateway = create_gateway_app(
        inner, settings.secret("gateway_token"), home / "gateway", backend=FakeServing(), front_door=key
    )
    backdate(app, gateway)
    on_demand_hooks(app)
    stop = threading.Event()
    coordinator = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=inner_port, log_level="warning"))
    threading.Thread(target=coordinator.run, daemon=True).start()
    deadline = time.monotonic() + COORDINATOR_START_SECONDS
    while not coordinator.started and time.monotonic() < deadline:
        time.sleep(0.05)
    start_worker(inner, home, settings.secret("worker_token"), node, stop)
    threading.Thread(target=serve_deployed, args=(app.state.sessions, node.host, stop), daemon=True).start()
    try:
        uvicorn.run(gateway, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        coordinator.should_exit = True
        stop.set()


if __name__ == "__main__":
    main()
