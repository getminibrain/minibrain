import json
import logging
import os
import sys
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.auth.addresses import loopback_name
from minibrain.auth.config import load_auth
from minibrain.data.delta import DELTA
from minibrain.data.remote import DATABASE, ICEBERG, S3_SOURCE
from minibrain.data.shared import FOLDER, UPLOAD
from minibrain.leader import Leader
from minibrain.ml.methods import DPO, GRPO
from minibrain.models.hardware import NodeReport
from minibrain.object_store import load_config as load_storage
from minibrain.policy import OTLP_HTTP, Policy
from minibrain.policy import load as load_policy
from minibrain.registry.compute import live_engines, pools
from minibrain.registry.models import (
    ApiKey,
    Connection,
    Dataset,
    Deployment,
    Feedback,
    LabellingRun,
    LiveScore,
    Model,
    ModelIndex,
    PlaygroundSession,
    Rebase,
    ReferenceModel,
    RequestLog,
    Source,
    UpstreamRoute,
    Version,
    VersionExport,
    VersionKind,
    now,
)
from minibrain.serve.select import ENGINES
from minibrain.settings import Settings
from minibrain.telemetry.prometheus import load_metrics_access
from minibrain.versions import library_version

log = logging.getLogger("minibrain.usage")

SCHEMA = 1
DESTINATION = "https://getminibrain.com/usage"
URL_ENV = "MINIBRAIN_USAGE_URL"
STATE_FILE = "usage.json"
DOCS = "https://getminibrain.com/docs/observability/usage-statistics"
NOTICE = (
    "minibrain sends anonymous usage counts once a day. Turn them off with MINIBRAIN_TELEMETRY=0, "
    "telemetry: false in minibrain.yaml or the switch under Settings, This install."
)
INTERVAL = timedelta(days=1)
FIRST_DELAY_SECONDS = 60.0
CHECK_SECONDS = 3600.0
TIMEOUT_SECONDS = 10.0
REQUEST_WINDOW = timedelta(days=1)
ACCELERATORS = ("cpu", "cuda", "rocm", "xpu", "mps")
OTHER = "other"
RANGES = (
    (1_000_000, "1000000+"),
    (100_000, "100000-999999"),
    (10_000, "10000-99999"),
    (1_000, "1000-9999"),
    (100, "100-999"),
    (10, "10-99"),
    (2, "2-9"),
    (1, "1"),
    (0, "0"),
)
EXTERNAL_KEYS = ("vault", "hsm", "kms")
SOURCE_FEATURES = {
    UPLOAD: "upload_sources",
    FOLDER: "folder_sources",
    S3_SOURCE: "s3_sources",
    DATABASE: "database_sources",
    ICEBERG: "iceberg_sources",
    DELTA: "delta_sources",
}
ROW_FEATURES: dict[str, tuple[type[Any], ColumnElement[bool] | None]] = {
    "connections": (Connection, None),
    "labelling": (LabellingRun, None),
    "prompt_versions": (Version, Version.kind == VersionKind.PROMPT),
    "fine_tuning": (Version, Version.kind == VersionKind.LORA),
    "full_fine_tuning": (Version, Version.kind == VersionKind.FULL),
    "dpo": (Version, Version.method == DPO),
    "grpo": (Version, Version.method == GRPO),
    "deployments": (Deployment, Deployment.model_id.is_not(None)),
    "base_model_deployments": (Deployment, Deployment.base_model_id.is_not(None)),
    "feedback": (Feedback, None),
    "live_scoring": (LiveScore, None),
    "reference_models": (ReferenceModel, None),
    "upstream_routes": (UpstreamRoute, None),
    "retrieval": (ModelIndex, None),
    "rebase": (Rebase, None),
    "playground": (PlaygroundSession, None),
    "api_keys": (ApiKey, None),
    "exports": (VersionExport, None),
}

Send = Callable[[str, dict[str, Any]], bool]


@dataclass(frozen=True)
class Status:
    on: bool
    switched_on: bool
    reachable: bool
    destination: str


@dataclass(frozen=True)
class Sent:
    install_id: str | None = None
    sent_at: datetime | None = None
    delivered: bool | None = None
    payload: dict[str, Any] | None = None


def destination() -> str:
    return os.environ.get(URL_ENV, "").strip() or DESTINATION


def secure(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" or (parsed.scheme == "http" and loopback_name(parsed.hostname))


def status_of(policy: Policy) -> Status:
    url = destination()
    switched = bool(policy["usage_statistics"])
    reachable = policy.outbound_allowed(url)
    return Status(on=switched and reachable, switched_on=switched, reachable=reachable, destination=url)


def status(session: Session) -> Status:
    return status_of(load_policy(session))


def in_range(count: int) -> str:
    return next(label for floor, label in RANGES if count >= floor)


def operating_system() -> str:
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return OTHER


def known(value: str, allowed: tuple[str, ...]) -> str:
    return value if value in allowed else OTHER


def counted(session: Session, entity: type[Any], *where: ColumnElement[bool]) -> int:
    return int(session.scalar(select(func.count()).select_from(entity).where(*where)) or 0)


def present(session: Session, query: Select[Any]) -> bool:
    return bool(session.scalar(select(query.exists())))


def row_features(session: Session) -> set[str]:
    found = {
        name
        for name, (entity, where) in ROW_FEATURES.items()
        if present(session, select(entity).where(where) if where is not None else select(entity))
    }
    kinds = set(session.scalars(select(Source.kind).distinct()))
    return found | {feature for kind, feature in SOURCE_FEATURES.items() if kind in kinds}


def setup_features(session: Session, settings: Settings, policy: Policy) -> set[str]:
    auth = load_auth()
    switches = {
        "single_sign_on": auth.oidc is not None,
        "proxy_sign_in": auth.proxy is not None,
        "s3_storage": load_storage(session).kind == "s3",
        "postgres": settings.database_url.startswith("postgresql"),
        "opentelemetry": policy["otel_protocol"] == OTLP_HTTP and bool(policy["otel_endpoint"]),
        "prometheus": load_metrics_access().enabled,
        "siem": policy["siem_protocol"] != "off" and bool(policy["siem_host"]),
        "external_keys": policy["encryption"] in EXTERNAL_KEYS,
    }
    return {name for name, on in switches.items() if on}


def features(session: Session, settings: Settings, policy: Policy) -> list[str]:
    return sorted(row_features(session) | setup_features(session, settings, policy))


def payload(session: Session, settings: Settings, node: NodeReport, install_id: str, policy: Policy) -> dict[str, Any]:
    found = pools(session, node)
    machines = [item for pool in found for item in pool.nodes]
    online = [item.report.accelerator for item in machines if item.online]
    requests = counted(session, RequestLog, RequestLog.at >= now() - REQUEST_WINDOW)
    return {
        "schema": SCHEMA,
        "install_id": install_id,
        "version": library_version("minibrain") or "unknown",
        "os": operating_system(),
        "engines": sorted({known(replica.engine, ENGINES) for replica in live_engines(session)}),
        "accelerators": sorted({known(kind, ACCELERATORS) for kind in online}),
        "counts": {
            "models": in_range(counted(session, Model)),
            "versions": in_range(counted(session, Version)),
            "datasets": in_range(counted(session, Dataset)),
            "machines": in_range(len(machines)),
            "requests": in_range(requests),
        },
        "features": features(session, settings, policy),
    }


def state_path(home: Path) -> Path:
    return home / STATE_FILE


def moment_of(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def read_sent(home: Path) -> Sent:
    path = state_path(home)
    try:
        found = json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, ValueError):
        found = {}
    if not isinstance(found, dict):
        found = {}
    return Sent(
        install_id=found.get("install_id") if isinstance(found.get("install_id"), str) else None,
        sent_at=moment_of(found.get("sent_at")),
        delivered=found.get("delivered") if isinstance(found.get("delivered"), bool) else None,
        payload=found.get("payload") if isinstance(found.get("payload"), dict) else None,
    )


def write_sent(home: Path, sent: Sent) -> None:
    path = state_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "install_id": sent.install_id,
        "sent_at": sent.sent_at.isoformat() if sent.sent_at else None,
        "delivered": sent.delivered,
        "payload": sent.payload,
    }
    scratch = path.with_suffix(".tmp")
    scratch.write_text(json.dumps(body, indent=2) + "\n")
    scratch.replace(path)


def install_id(home: Path) -> str:
    sent = read_sent(home)
    if sent.install_id:
        return sent.install_id
    made = str(uuid.uuid4())
    write_sent(home, Sent(install_id=made))
    return made


def post(url: str, body: dict[str, Any]) -> bool:
    if not secure(url):
        log.warning("usage counts go only over HTTPS; %s is not, so they are not sent", url)
        return False
    agent = f"minibrain/{library_version('minibrain') or 'unknown'}"
    try:
        response = httpx.post(
            url, json=body, timeout=TIMEOUT_SECONDS, follow_redirects=False, headers={"User-Agent": agent}
        )
    except httpx.HTTPError:
        return False
    return response.is_success


class UsageReporter:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        node: Callable[[], NodeReport],
        send: Send = post,
        clock: Callable[[], datetime] = now,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.node = node
        self.send = send
        self.clock = clock

    def due(self, moment: datetime) -> bool:
        last = read_sent(self.settings.home).sent_at
        return last is None or moment - last >= INTERVAL

    def run_once(self) -> bool:
        moment = self.clock()
        with self.sessions() as session:
            policy = load_policy(session)
            found = status_of(policy)
            if not found.on or not self.due(moment):
                return False
            made = install_id(self.settings.home)
            body = payload(session, self.settings, self.node(), made, policy)
        delivered = self.send(found.destination, body)
        write_sent(self.settings.home, Sent(install_id=made, sent_at=moment, delivered=delivered, payload=body))
        if not delivered:
            log.info("usage counts could not be sent to %s; dropped until tomorrow", found.destination)
        return delivered

    def forever(self, stop: threading.Event, leader: Leader) -> None:
        if stop.wait(FIRST_DELAY_SECONDS):
            return
        while True:
            try:
                if leader.held():
                    self.run_once()
            except Exception:
                log.warning("usage counts were not sent", exc_info=True)
            if stop.wait(CHECK_SECONDS):
                return


def start_notice(sessions: sessionmaker[Session]) -> str | None:
    with sessions() as session:
        return NOTICE if status(session).on else None
