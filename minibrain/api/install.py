import io
import json
import os
import platform
import sys
import zipfile
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pydantic
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import func, make_url, select
from sqlalchemy.orm import Session

from minibrain.api.access import admin
from minibrain.api.deps import LocalNodeDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.names_models import names_status
from minibrain.api.schemas import NamesStatus
from minibrain.api.system import database_store, storage_settings
from minibrain.artifacts import ArtifactStore
from minibrain.auth.engine_certificates import summary as authority_summary
from minibrain.auth.identity import current_actor
from minibrain.data.https_json import HTTPS_SOURCE, origin_of
from minibrain.data.limits import load_limits
from minibrain.data.splits import EVAL_MAX, GOLDEN_MAX, MIN_ROWS, SHOTS_MAX
from minibrain.known_secrets import known_secrets, scrubbed
from minibrain.models import hub
from minibrain.models.catalog import LABEL as CATALOGUE_LABEL
from minibrain.models.catalog import SNAPSHOT_KEY, bundled, catalog_refusal, catalog_url, daily_sync
from minibrain.models.hardware import NodeReport
from minibrain.models.sources import s3_endpoint
from minibrain.policy import describe
from minibrain.policy import load as load_policy
from minibrain.product_feedback import LABEL as FEEDBACK_LABEL
from minibrain.product_feedback import reach
from minibrain.recent_logs import RECENT
from minibrain.recipes import DEFAULT_RECIPE
from minibrain.redaction import redact
from minibrain.references.store import reference_destinations, reference_label
from minibrain.registry.compute import NODE_FRESH, pools
from minibrain.registry.models import AuditEvent, BaseModel, CatalogModel, Job, JobStatus, Node, Source, now
from minibrain.registry.settings_store import read
from minibrain.settings import REPO_ROOT, Settings
from minibrain.siem import target_of
from minibrain.telemetry.logs import log_format
from minibrain.telemetry.prometheus import load_metrics_access
from minibrain.telemetry.target import OtlpTarget, TargetError
from minibrain.telemetry.target import target_of as otlp_target_of
from minibrain.telemetry.usage import DOCS as USAGE_DOCS
from minibrain.telemetry.usage import NOTICE as USAGE_NOTICE
from minibrain.telemetry.usage import read_sent
from minibrain.telemetry.usage import status_of as usage_status_of
from minibrain.upstream.store import route_destinations, route_label
from minibrain.versions import library_version, running

router = APIRouter(prefix="/api/system")

BUILD_FILE = Path(__file__).resolve().parent.parent / "build.json"
ENVIRONMENT_PREFIXES = ("MINIBRAIN_", "HF_", "HUGGING_FACE_", "AWS_")
RECENT_FAILURES = 20
USAGE_LABEL = "Usage statistics"
DIAGNOSTICS_ACTION = "diagnostics.download"


class InstallSoftware(pydantic.BaseModel):
    minibrain: str
    commit: str | None
    python: str
    duckdb: str | None
    torch: str | None
    transformers: str | None
    presidio: str | None
    spacy: str | None
    system: str
    arch: str


class InstallPlaces(pydantic.BaseModel):
    host: str
    home: str
    database_kind: Literal["sqlite", "postgres"]
    database_location: str
    database_bytes: int | None
    storage_kind: Literal["local", "s3"]
    storage_location: str
    storage_bucket: str | None
    storage_endpoint: str | None
    web_path: str
    web_url: str | None
    web_built_at: datetime | None
    web_bundle: str | None


class InstallCatalogue(pydantic.BaseModel):
    snapshot: str | None
    bundled_snapshot: str
    source: str
    entries: int
    synced_at: datetime | None
    models: int
    models_verified_at: datetime | None


class InstallCompute(pydantic.BaseModel):
    pools: int
    machines: int
    machines_online: int
    workers_online: int
    engines_online: int


class InstallEndpoint(pydantic.BaseModel):
    name: str
    url: str
    allowed: bool
    by_policy: bool
    inside_network: bool = pydantic.Field(
        default=False, description="An admin marked the address as a private endpoint inside your network."
    )


class InstallEngineTls(pydantic.BaseModel):
    on: bool = pydantic.Field(description="Whether gateways reach engines on other machines only over TLS.")
    locked: bool
    source: str
    authority: str | None = pydantic.Field(description="SHA-256 fingerprint of this install's engine CA certificate.")
    authority_expires_at: datetime | None
    certificates: int = pydantic.Field(description="Engine certificates that are neither expired nor revoked.")


class InstallNetwork(pydantic.BaseModel):
    mode: Literal["open", "allowlist", "offline"]
    locked: bool
    source: str
    allowed_hosts: list[str]
    endpoints: list[InstallEndpoint]
    engine_tls: InstallEngineTls


class InstallObservability(pydantic.BaseModel):
    otlp: bool
    metrics: bool
    metrics_token: bool
    metrics_addresses: list[str]
    log_format: Literal["text", "json"]


class InstallUsage(pydantic.BaseModel):
    on: bool = pydantic.Field(description="Whether usage counts are sent: switched on and allowed by the network.")
    switched_on: bool
    locked: bool
    source: str
    reachable: bool = pydantic.Field(description="Whether the network policy allows the destination.")
    notice: str
    docs: str
    destination: str
    sent_at: datetime | None
    delivered: bool | None
    payload: dict[str, Any] | None = pydantic.Field(description="The last payload sent, in full.")


class InstallInfo(pydantic.BaseModel):
    software: InstallSoftware
    places: InstallPlaces
    catalogue: InstallCatalogue
    compute: InstallCompute
    network: InstallNetwork
    usage: InstallUsage
    observability: InstallObservability
    names: NamesStatus


def git_commit(git: Path) -> str | None:
    if git.is_file():
        git = git.parent / git.read_text().strip().removeprefix("gitdir: ")
    head = git / "HEAD"
    if not head.is_file():
        return None
    text = head.read_text().strip()
    if not text.startswith("ref: "):
        return text or None
    ref = text.removeprefix("ref: ")
    common = git / "commondir"
    root = git / common.read_text().strip() if common.is_file() else git
    loose = root / ref
    if loose.is_file():
        return loose.read_text().strip() or None
    packed = root / "packed-refs"
    lines = packed.read_text().splitlines() if packed.is_file() else []
    return next((sha for sha, _, name in (line.partition(" ") for line in lines) if name == ref), None)


def build_commit() -> str | None:
    if BUILD_FILE.is_file():
        return json.loads(BUILD_FILE.read_text()).get("commit") or None
    return git_commit(REPO_ROOT / ".git")


def system_name() -> str:
    if sys.platform == "darwin":
        release = platform.mac_ver()[0]
        return f"macOS {release}".strip()
    if sys.platform.startswith("linux"):
        try:
            pretty = platform.freedesktop_os_release().get("PRETTY_NAME")
        except OSError:
            pretty = None
        return f"{pretty or 'Linux'}, kernel {platform.release()}"
    return f"{platform.system()} {platform.release()}".strip()


def software() -> InstallSoftware:
    return InstallSoftware(
        minibrain=running(),
        commit=build_commit(),
        python=platform.python_version(),
        duckdb=library_version("duckdb"),
        torch=library_version("torch"),
        transformers=library_version("transformers"),
        presidio=library_version("presidio-analyzer"),
        spacy=library_version("spacy"),
        system=system_name(),
        arch=platform.machine(),
    )


def web_build(dist: Path) -> tuple[datetime | None, str | None]:
    index = dist / "index.html"
    if not index.is_file():
        return None, None
    bundles = sorted(path.name for path in (dist / "assets").glob("index-*.js"))
    return datetime.fromtimestamp(index.stat().st_mtime, UTC), bundles[0] if bundles else None


def places(session: Session, settings: Settings, store: ArtifactStore, node: NodeReport) -> InstallPlaces:
    database = database_store(settings)
    storage = storage_settings(session, settings, store)
    built_at, bundle = web_build(settings.web_dist)
    s3 = storage.kind == "s3"
    return InstallPlaces(
        host=node.host,
        home=str(settings.home),
        database_kind="postgres" if database.kind == "postgres" else "sqlite",
        database_location=database.location,
        database_bytes=database.used_bytes,
        storage_kind=storage.kind,
        storage_location=storage.location,
        storage_bucket=storage.bucket if s3 else None,
        storage_endpoint=storage.endpoint if s3 else None,
        web_path=str(settings.web_dist),
        web_url=settings.ui_url,
        web_built_at=built_at,
        web_bundle=bundle,
    )


def catalogue(session: Session) -> InstallCatalogue:
    shipped = bundled()
    return InstallCatalogue(
        snapshot=read(session, SNAPSHOT_KEY),
        bundled_snapshot=shipped["snapshot"],
        source=shipped.get("source", ""),
        entries=int(session.scalar(select(func.count(CatalogModel.id))) or 0),
        synced_at=session.scalar(select(func.max(CatalogModel.synced_at))),
        models=int(session.scalar(select(func.count(BaseModel.id))) or 0),
        models_verified_at=session.scalar(select(func.max(BaseModel.verified_at))),
    )


def compute(session: Session, node: NodeReport) -> InstallCompute:
    found = pools(session, node)
    machines = [item for pool in found for item in pool.nodes]
    fresh = session.scalars(select(Node).where(Node.seen_at >= now() - NODE_FRESH))
    return InstallCompute(
        pools=len(found),
        machines=len(machines),
        machines_online=sum(item.online for item in machines),
        workers_online=sum("worker" in item.roles for item in fresh),
        engines_online=sum(len(pool.engines) for pool in found),
    )


def engine_tls(session: Session, described: dict[str, Any]) -> InstallEngineTls:
    found = authority_summary(session)
    return InstallEngineTls(
        on=bool(described["value"]),
        locked=bool(described["locked"]),
        source=str(described["source"]),
        authority=found.fingerprint,
        authority_expires_at=found.expires_at,
        certificates=found.live,
    )


def network(session: Session, settings: Settings, store: ArtifactStore) -> InstallNetwork:
    policy = load_policy(session)
    policies = {item["name"]: item for item in describe(session)}
    described = policies["network"]
    governed = [("Hugging Face", hub.endpoint()), ("Model imports from S3", s3_endpoint())]
    endpoints = [
        InstallEndpoint(name=name, url=url, allowed=policy.outbound_allowed(url), by_policy=True)
        for name, url in governed
    ]
    endpoints.append(
        InstallEndpoint(
            name=CATALOGUE_LABEL,
            url=catalog_url(),
            allowed=catalog_refusal(policy) is None,
            by_policy=True,
        )
    )
    endpoints += [
        InstallEndpoint(
            name=reference_label(reference),
            url=reference.base_url,
            allowed=allowed,
            by_policy=True,
            inside_network=reference.inside_network,
        )
        for reference, allowed in reference_destinations(session)
    ]
    endpoints += [
        InstallEndpoint(
            name=route_label(route),
            url=route.reference_model.base_url,
            allowed=allowed,
            by_policy=True,
            inside_network=route.reference_model.inside_network,
        )
        for route, allowed in route_destinations(session)
        if route.reference_model is not None
    ]
    endpoints += [
        InstallEndpoint(
            name=f"HTTPS JSON source {source.name}",
            url=origin_of(source.path or ""),
            allowed=policy.outbound_allowed(source.path or ""),
            by_policy=True,
        )
        for source in session.scalars(select(Source).where(Source.kind == HTTPS_SOURCE).order_by(Source.name))
    ]
    storage = storage_settings(session, settings, store)
    if storage.kind == "s3" and storage.endpoint:
        endpoints.append(InstallEndpoint(name="Artifact storage", url=storage.endpoint, allowed=True, by_policy=False))
    siem = target_of(policy)
    if siem is not None:
        endpoints.append(InstallEndpoint(name="SIEM export", url=siem.describe(), allowed=True, by_policy=False))
    collector = otlp_target(policy.values)
    for name, url in collector.urls() if collector is not None else []:
        endpoints.append(InstallEndpoint(name=name, url=url, allowed=True, by_policy=False))
    feedback = reach(policy)
    endpoints.append(
        InstallEndpoint(name=FEEDBACK_LABEL, url=feedback.destination, allowed=feedback.allowed, by_policy=True)
    )
    counts = usage_status_of(policy)
    if counts.switched_on:
        endpoints.append(
            InstallEndpoint(name=USAGE_LABEL, url=counts.destination, allowed=counts.reachable, by_policy=True)
        )
    return InstallNetwork(
        mode=policy["network"],
        locked=bool(described["locked"]),
        source=str(described["source"]),
        allowed_hosts=list(policy["allowed_hosts"]),
        endpoints=endpoints,
        engine_tls=engine_tls(session, policies["engine_tls"]),
    )


def otlp_target(values: dict[str, Any]) -> OtlpTarget | None:
    try:
        return otlp_target_of(values | {"otel_headers": None})
    except TargetError:
        return None


def observability(session: Session) -> InstallObservability:
    access = load_metrics_access()
    return InstallObservability(
        otlp=otlp_target(load_policy(session).values) is not None,
        metrics=access.enabled,
        metrics_token=access.token is not None,
        metrics_addresses=[str(network) for network in access.networks],
        log_format="json" if log_format() == "json" else "text",
    )


def usage(session: Session, settings: Settings) -> InstallUsage:
    found = usage_status_of(load_policy(session))
    described = next(item for item in describe(session) if item["name"] == "usage_statistics")
    sent = read_sent(settings.home)
    return InstallUsage(
        on=found.on,
        switched_on=found.switched_on,
        locked=bool(described["locked"]),
        source=str(described["source"]),
        reachable=found.reachable,
        notice=USAGE_NOTICE,
        docs=USAGE_DOCS,
        destination=found.destination,
        sent_at=sent.sent_at,
        delivered=sent.delivered,
        payload=sent.payload,
    )


def install_info(session: Session, settings: Settings, store: ArtifactStore, node: NodeReport) -> InstallInfo:
    return InstallInfo(
        software=software(),
        places=places(session, settings, store, node),
        catalogue=catalogue(session),
        compute=compute(session, node),
        network=network(session, settings, store),
        usage=usage(session, settings),
        observability=observability(session),
        names=names_status(session, settings),
    )


@router.get("/install", dependencies=[Depends(admin)], summary="Read install facts")
def install(session: SessionDep, settings: SettingsDep, store: StoreDep, node: LocalNodeDep) -> InstallInfo:
    return install_info(session, settings, store, node)


def settings_summary(session: Session, settings: Settings, store: ArtifactStore) -> dict[str, Any]:
    return {
        "home": str(settings.home),
        "web_dist": str(settings.web_dist),
        "ui_url": settings.ui_url,
        "database_url": make_url(settings.database_url).render_as_string(hide_password=True),
        "storage": storage_settings(session, settings, store).model_dump(exclude={"access_key"}),
        "catalogue": {"url": catalog_url(), "daily_sync": daily_sync(session)},
        "hugging_face": {"endpoint": hub.endpoint(), "token_set": hub.token() is not None, "offline": hub.offline()},
        "data_limits": asdict(load_limits(session)),
        "training": {
            "recipe": DEFAULT_RECIPE,
            "splits": {"golden": GOLDEN_MAX, "eval": EVAL_MAX, "shots": SHOTS_MAX, "min_rows": MIN_ROWS},
        },
        "environment_variables_set": sorted(name for name in os.environ if name.startswith(ENVIRONMENT_PREFIXES)),
    }


def jobs_summary(session: Session) -> dict[str, Any]:
    counts = session.execute(select(Job.kind, Job.status, func.count()).group_by(Job.kind, Job.status)).all()
    failed = session.scalars(
        select(Job).where(Job.status == JobStatus.FAILED).order_by(Job.id.desc()).limit(RECENT_FAILURES)
    )
    return {
        "counts": [{"kind": kind, "status": status, "count": count} for kind, status, count in counts],
        "recent_failures": [
            {
                "id": job.id,
                "kind": job.kind,
                "attempt": job.attempt,
                "error_code": job.error_code,
                "error": job.error,
                "finished_at": job.finished_at,
            }
            for job in failed
        ],
    }


def as_json(value: Any) -> str:
    return json.dumps(redact(value), indent=2, sort_keys=True, default=str) + "\n"


def diagnostics_files(session: Session, settings: Settings, store: ArtifactStore, node: NodeReport) -> dict[str, str]:
    return {
        "install.json": as_json(install_info(session, settings, store, node).model_dump(mode="json")),
        "machine.json": as_json(node.as_dict()),
        "settings.json": as_json(settings_summary(session, settings, store)),
        "policies.json": as_json(
            {item["name"]: {"value": item["value"], "source": item["source"]} for item in describe(session)}
        ),
        "jobs.json": as_json(jobs_summary(session)),
        "server.log": RECENT.text() or "No warnings or errors logged since the server started.\n",
    }


@router.get(
    "/diagnostics",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
    dependencies=[Depends(admin)],
    summary="Download diagnostics",
)
def diagnostics(session: SessionDep, settings: SettingsDep, store: StoreDep, node: LocalNodeDep) -> Response:
    stamp = now().strftime("%Y%m%d-%H%M%S")
    folder = f"minibrain-diagnostics-{stamp}"
    secrets = known_secrets(session, settings)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in diagnostics_files(session, settings, store, node).items():
            archive.writestr(f"{folder}/{name}", scrubbed(text, secrets))
    detail = {"name": f"{folder}.zip", "size_bytes": buffer.tell()}
    session.add(AuditEvent(actor=current_actor(), action=DIAGNOSTICS_ACTION, target="diagnostics", detail=detail))
    session.commit()
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{folder}.zip"'},
    )
