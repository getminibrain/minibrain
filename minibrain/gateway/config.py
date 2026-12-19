import hashlib
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Collection, Container
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import anyio
from anyio import to_thread
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.artifacts import ArtifactStore
from minibrain.auth.accounts import access_groups_of, roles_for
from minibrain.auth.config import AuthConfig
from minibrain.auth.engine_certificates import engine_trust
from minibrain.auth.roles import Role
from minibrain.connections.vault import unseal
from minibrain.coordinator_link import GATEWAY_KEY_ENV, CoordinatorLink, token_refused
from minibrain.gateway.capacity import DEFAULT_STREAM_MINUTES
from minibrain.lifecycle import STOPPING
from minibrain.models.deployments import (
    deployed_base,
    deployed_bases,
    engine_key,
    moving_to,
    owner_row,
    pinned_pool,
    served_name,
    serving_pool,
)
from minibrain.models.full_versions import engine_spec
from minibrain.models.handover import advance_moves
from minibrain.models.hardware import LOCAL_POOL
from minibrain.models.health import served_problem
from minibrain.models.on_demand import Place, copies_wanted, draining_places, hold_places, place_of, unloaded_places
from minibrain.models.registry import missing_files
from minibrain.models.safety import guard_specs, install_safety, model_safety
from minibrain.models.trial_placements import trials
from minibrain.policy import Policy
from minibrain.policy import load as load_policy
from minibrain.registry.compute import live_engines
from minibrain.registry.files import ref
from minibrain.registry.models import (
    ApiKey,
    BaseModel,
    BaseModelStatus,
    Deployment,
    KeyScope,
    Model,
    ReservedName,
    Teardown,
    TeardownKind,
    UpstreamRoute,
    User,
    VersionKind,
    VersionStatus,
)
from minibrain.registry.models import Worker as WorkerRow
from minibrain.registry.service import NotFoundError, adapter_name, deleted_on
from minibrain.releases import refusal_of
from minibrain.retrieval.service import model_plan
from minibrain.settings import Settings, place
from minibrain.tasks.service import prompting_of
from minibrain.telemetry.target import shared_values
from minibrain.upstream.store import owner_of as route_owner

log = logging.getLogger("minibrain.gateway")


@dataclass(frozen=True)
class Route:
    name: str
    owner: str
    model_id: int | None
    base_model_id: str | None
    slug: str
    version: int | None
    kind: str
    base_model: str
    adapter: dict[str, Any] | None
    prompting: dict[str, Any] | None = None
    contract: int | None = None
    preset: str = ""
    request_bodies: bool = False
    safety: dict[str, Any] | None = None
    pool: str | None = None
    retrieval: dict[str, Any] | None = None


@dataclass(frozen=True)
class Grant:
    key_id: int
    owners: tuple[str, ...]
    expires_at: str | None = None
    all_models: bool = False
    all_documents: bool = False
    access_groups: tuple[str, ...] = ()

    def expired(self, moment: datetime) -> bool:
        return self.expires_at is not None and datetime.fromisoformat(self.expires_at) <= moment

    def covers(self, route: "Route") -> bool:
        return self.owns(route.owner)

    def owns(self, owner: str) -> bool:
        return self.all_models or owner in self.owners

    def reachable(self, models: dict[str, list[str]]) -> list[str]:
        owners = sorted(models) if self.all_models else self.owners
        return [name for owner in owners for name in models.get(owner, [])]

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Grant":
        return Grant(
            key_id=data["key_id"],
            owners=tuple(data["owners"]),
            expires_at=data.get("expires_at"),
            all_models=bool(data.get("all_models", False)),
            all_documents=bool(data.get("all_documents", False)),
            access_groups=tuple(data.get("access_groups") or ()),
        )


def owner_of(model_id: int | None, base_model_id: str | None) -> str:
    return f"model:{model_id}" if model_id is not None else f"base:{base_model_id}"


def scope_owner(scope: KeyScope) -> str:
    if scope.upstream_route_id is not None:
        return route_owner(scope.upstream_route_id)
    return owner_of(scope.model_id, scope.base_model_id)


def grant_of(key: ApiKey, held: Collection[str] | None = None) -> Grant:
    groups = tuple(key.access_groups or ())
    return Grant(
        key_id=key.id,
        owners=tuple(scope_owner(scope) for scope in key.scopes),
        expires_at=key.expires_at.isoformat() if key.expires_at else None,
        all_models=key.all_models,
        all_documents=key.all_documents and held is None,
        access_groups=groups if held is None else tuple(group for group in groups if group in held),
    )


def groups_held(user: User, role: Role | None) -> set[str] | None:
    return None if role == Role.ADMIN else set(access_groups_of(user))


@dataclass(frozen=True)
class Upstream:
    name: str
    owner: str
    route_id: int
    reference: str
    provider: str
    provider_model: str
    host: str
    request_bodies: bool = False


@dataclass(frozen=True)
class GatewayConfig:
    version: str
    routes: dict[str, Route] = field(default_factory=dict)
    keys: dict[str, Grant] = field(default_factory=dict)
    models: dict[str, list[str]] = field(default_factory=dict)
    engines: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    bases: dict[str, dict[str, Any]] = field(default_factory=dict)
    problems: dict[str, str] = field(default_factory=dict)
    guards: dict[str, dict[str, Any]] = field(default_factory=dict)
    deleted: dict[str, str] = field(default_factory=dict)
    placements: dict[str, dict[str, int]] = field(default_factory=dict)
    stopping: dict[str, str] = field(default_factory=dict)
    engine_tls: dict[str, Any] = field(default_factory=dict)
    upstream: dict[str, Upstream] = field(default_factory=dict)
    telemetry: dict[str, Any] = field(default_factory=dict)
    limits: dict[str, Any] = field(default_factory=dict)
    holds: dict[str, dict[str, float]] = field(default_factory=dict)
    unloaded: dict[str, list[str]] = field(default_factory=dict)
    built_at: float = 0.0

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    def stable_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @staticmethod
    def from_json(raw: str) -> "GatewayConfig":
        data = json.loads(raw)
        return GatewayConfig(
            version=data["version"],
            routes={name: Route(**route) for name, route in data["routes"].items()},
            keys={digest: Grant.from_dict(grant) for digest, grant in data["keys"].items()},
            models=dict(data["models"]),
            engines={base: replicas_of(found) for base, found in data.get("engines", {}).items()},
            bases=dict(data.get("bases", {})),
            problems=dict(data.get("problems", {})),
            guards=dict(data.get("guards", {})),
            deleted=dict(data.get("deleted", {})),
            placements={base: dict(found) for base, found in data.get("placements", {}).items()},
            stopping=dict(data.get("stopping", {})),
            engine_tls=dict(data.get("engine_tls", {})),
            upstream={name: Upstream(**found) for name, found in data.get("upstream", {}).items()},
            telemetry=dict(data.get("telemetry", {})),
            limits=dict(data.get("limits", {})),
            holds={key: dict(found) for key, found in data.get("holds", {}).items()},
            unloaded={key: list(found) for key, found in data.get("unloaded", {}).items()},
            built_at=float(data.get("built_at") or 0.0),
        )


Replicas = dict[str, list[dict[str, str]]]


def replicas_of(found: Any) -> list[dict[str, str]]:
    return [{"url": found}] if isinstance(found, str) else [dict(item) for item in found]


EMPTY = GatewayConfig(version="empty")


def routes_for(session: Session, model: Model, bodies: bool) -> list[Route]:
    guarded = model_safety(session, model).as_route()
    return [replace(route, safety=guarded) for route in model_routes(session, model, bodies)]


def model_routes(session: Session, model: Model, bodies: bool) -> list[Route]:
    ready = sorted((v for v in model.versions if v.status == VersionStatus.READY), key=lambda v: v.number)
    plan = model_plan(session, model)
    retrieval = plan.as_dict() if plan is not None else None
    routes: list[Route] = []
    deployment = model.deployment
    held = pinned_pool(session, model)
    for version in ready:
        adapter = None
        if version.kind == VersionKind.LORA and version.adapter_artifact_id is not None:
            adapter = {
                "name": adapter_name(model.slug, version.number),
                "artifact": ref(session, version.adapter_artifact_id),
                "base_hash": version.base_hash,
            }
        route = Route(
            name=f"{model.slug}@{version.number}",
            owner=owner_of(model.id, None),
            model_id=model.id,
            base_model_id=None,
            slug=model.slug,
            version=version.number,
            kind=version.kind,
            base_model=engine_key(model, version),
            adapter=adapter,
            prompting=prompting_of(version).as_dict(),
            contract=version.contract_number,
            preset=model.preset,
            request_bodies=bodies,
            retrieval=retrieval,
            pool=held,
        )
        routes.append(route)
        if deployment is not None and version.number == model.current_version:
            routes.append(replace(route, name=model.slug, pool=serving_pool(deployment)))
    if deployment is not None and not any(route.name == model.slug for route in routes):
        routes.append(
            replace(
                base_route_for(deployed_base(model)),
                name=model.slug,
                owner=owner_of(model.id, None),
                model_id=model.id,
                base_model_id=None,
                slug=model.slug,
                request_bodies=bodies,
                pool=serving_pool(deployment),
            )
        )
    return routes


def being_undeployed(slug: str) -> str:
    return f"{slug} is being undeployed, so its versions do not answer until it has stopped"


def base_route_for(base_model_id: str) -> Route:
    return Route(
        name=base_model_id,
        owner=owner_of(None, base_model_id),
        model_id=None,
        base_model_id=base_model_id,
        slug=base_model_id,
        version=None,
        kind="base",
        base_model=base_model_id,
        adapter=None,
    )


def base_route(base: BaseModel) -> Route:
    return base_route_for(base.id)


def build_config(
    session: Session, store: ArtifactStore, settings: Settings, engines: Replicas, auth: AuthConfig
) -> GatewayConfig:
    policy = load_policy(session)
    teardowns = list(session.scalars(select(Teardown)))
    deleting = {item.model_id for item in teardowns if item.kind == TeardownKind.DELETE}
    dropped = {item.base_model_id for item in teardowns if item.kind == TeardownKind.DELETE}
    undeploying = {item.model_id for item in teardowns if item.kind == TeardownKind.UNDEPLOY}
    routes: dict[str, Route] = {}
    stopping: dict[str, str] = {}
    for model in session.scalars(select(Model).order_by(Model.id)):
        if model.id in deleting:
            continue
        if model.id in undeploying:
            stopping[model.slug] = owner_of(model.id, None)
            continue
        bodies = policy.keeps_bodies(model.request_bodies)
        routes |= {route.name: route for route in routes_for(session, model, bodies)}
    available = deployed_bases().where(BaseModel.status == BaseModelStatus.AVAILABLE)
    default = bool(policy["request_bodies"])
    guarded = install_safety(session).as_route()
    for base in session.scalars(available):
        found = base.deployment
        if found is not None and base.id not in dropped:
            routes[base.id] = replace(
                base_route(base), request_bodies=default, safety=guarded, pool=serving_pool(found)
            )
    ready = ready_places(engines)
    drains = draining_places(session)
    wanted = {
        served_name(owner_row(found)): (
            copies_wanted(found, place_of(found) in ready),
            copies_wanted(found, place_of(found) in ready, place_of(found) in drains),
            moving_to(found),
        )
        for found in session.scalars(select(Deployment))
    }
    bases: dict[str, dict[str, Any]] = {}
    problems: dict[str, str] = {}
    guards = {str(route.safety["model"]) for route in routes.values() if route.safety}
    for key in sorted({route.base_model for route in routes.values()} | guards):
        base = session.get(BaseModel, key)
        try:
            bases[key] = engine_spec(session, settings, key).as_dict()
        except NotFoundError:
            routes = {name: route for name, route in routes.items() if route.base_model != key}
            continue
        problem = served_problem(base, missing_files(settings, base)) if base is not None else None
        if problem is not None:
            problems[key] = problem
    serving = placed(routes, {name: (count, target) for name, (count, _, target) in wanted.items()})
    placements = placed(routes, {name: (kept, target) for name, (_, kept, target) in wanted.items()})
    upstream = upstream_routes(session, policy, set(routes))
    models: dict[str, list[str]] = {}
    for route in routes.values():
        models.setdefault(route.owner, []).append(route.name)
    for forward in upstream.values():
        models.setdefault(forward.owner, []).append(forward.name)
    models = {owner: sorted(names, key=lambda name: ("@" in name, name)) for owner, names in models.items()}
    keys = grants_of_people_with_a_role(session, auth)
    asleep = sleeping(session, serving)
    config = GatewayConfig(
        version="",
        routes=routes,
        keys=keys,
        models=models,
        engines=awake(engines, asleep),
        bases=bases,
        problems=problems,
        guards=guard_specs(session, settings),
        deleted={reserved.name: deleted_on(reserved) for reserved in session.scalars(select(ReservedName))},
        placements=placements,
        stopping=stopping,
        engine_tls=engine_trust(session, policy).as_dict(),
        upstream=upstream,
        telemetry=shared_values(policy.values, lambda token, context: unseal(settings, token, context)),
        limits={STALE_HOURS: policy[STALE_POLICY], STREAM_MINUTES: policy[STREAM_POLICY]},
        holds=hold_places(session, float(policy[HOLD_POLICY]) * 60),
        unloaded=unloaded_pools(asleep),
    )
    return replace(config, version=hash_of(config.stable_json()))


def placed(routes: dict[str, Route], wanted: dict[str, tuple[int, str | None]]) -> dict[str, dict[str, int]]:
    placements: dict[str, dict[str, int]] = {}
    for name, (count, target) in wanted.items():
        route = routes.get(name)
        if count and route is not None and route.pool is not None:
            pools_of = placements.setdefault(route.base_model, {})
            for pool in {route.pool, target or route.pool}:
                pools_of[pool] = max(pools_of.get(pool, 0), count)
    return placements


def ready_places(engines: Replicas) -> set[Place]:
    return {(key, entry.get("pool", LOCAL_POOL)) for key, found in engines.items() for entry in found if ready(entry)}


def ready(entry: dict[str, str]) -> bool:
    return entry.get("state", "ready") == "ready"


def sleeping(session: Session, placements: dict[str, dict[str, int]]) -> set[Place]:
    tried = trials(session)
    return {
        (key, pool)
        for key, pool in unloaded_places(session)
        if pool not in placements.get(key, {}) and tried.get(key) != pool
    }


def awake(engines: Replicas, asleep: set[Place]) -> Replicas:
    found = {
        key: [entry for entry in entries if (key, entry.get("pool", LOCAL_POOL)) not in asleep]
        for key, entries in engines.items()
    }
    return {key: entries for key, entries in found.items() if entries}


def unloaded_pools(asleep: set[Place]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for key, pool in sorted(asleep):
        found.setdefault(key, []).append(pool)
    return found


def hold_of(config: "GatewayConfig", key: str, pool: str | None) -> float | None:
    found = config.holds.get(key, {})
    if pool is not None:
        return found.get(pool)
    return max(found.values(), default=None)


def upstream_routes(session: Session, policy: Policy, taken: set[str]) -> dict[str, Upstream]:
    found: dict[str, Upstream] = {}
    for route in session.scalars(select(UpstreamRoute).order_by(UpstreamRoute.id)):
        if route.name in taken:
            continue
        reference = route.reference_model
        found[route.name] = Upstream(
            name=route.name,
            owner=route_owner(route.id),
            route_id=route.id,
            reference=reference.name if reference is not None else "",
            provider=reference.provider if reference is not None else "",
            provider_model=reference.model if reference is not None else "",
            host=(urlparse(reference.base_url).hostname or "") if reference is not None else "",
            request_bodies=policy.keeps_bodies(route.request_bodies),
        )
    return found


def live_keys() -> Select[ApiKey]:
    creator = select(User.id).where(User.id == ApiKey.created_by_id, User.disabled.is_(True))
    return select(ApiKey).where(or_(ApiKey.created_by_id.is_(None), ~creator.exists()))


def grants_of_people_with_a_role(session: Session, auth: AuthConfig) -> dict[str, Grant]:
    keys = list(session.scalars(live_keys()))
    creators = {key.created_by_id for key in keys if key.created_by_id is not None}
    people = {user.id: user for user in session.scalars(select(User).where(User.id.in_(creators)))} if creators else {}
    roles = {user_id: role for user_id, role in roles_for(session, people.values(), auth).items() if role is not None}
    held = {user_id: groups_held(people[user_id], role) for user_id, role in roles.items()}
    return {
        key.digest: grant_of(key, held.get(key.created_by_id) if key.created_by_id is not None else None)
        for key in keys
        if key.created_by_id is None or key.created_by_id in roles
    }


def worker_zones(session: Session) -> dict[str, str]:
    found = session.execute(select(WorkerRow.pool, WorkerRow.host, WorkerRow.zone).where(WorkerRow.zone.is_not(None)))
    return {f"{pool}/{host}": zone for pool, host, zone in found if zone}


def registered_replicas(session: Session, problems: Container[str]) -> Replicas:
    found: Replicas = {}
    zones = worker_zones(session)
    for replica in live_engines(session):
        if replica.base_model not in problems:
            entry = {"id": replica.id, "url": replica.url, "engine": replica.engine, "pool": replica.pool}
            entry |= {"state": replica.state}
            zone = zones.get(replica.node_id)
            found.setdefault(replica.base_model, []).append(entry | ({"zone": zone} if zone else {}))
    return found


def remote_only(config: GatewayConfig) -> frozenset[str]:
    return frozenset(key for key, found in config.placements.items() if found and LOCAL_POOL not in found)


def kept_running(config: GatewayConfig) -> frozenset[str]:
    placed = {key for key, found in config.placements.items() if LOCAL_POOL in found}
    guarded = [route.safety for route in config.routes.values() if route.safety and route.base_model in placed]
    return frozenset(placed | {str(safety["model"]) for safety in guarded})


def local_engines(config: GatewayConfig, asked: set[str]) -> list[str]:
    servable = {key for key in config.bases if key not in config.problems}
    return sorted((kept_running(config) & servable) | (asked - remote_only(config) - config.problems.keys()))


def hash_of(payload: str) -> str:
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def stream_minutes(source: Callable[[], GatewayConfig]) -> Callable[[], float]:
    def minutes() -> float:
        return float(source().limits.get(STREAM_MINUTES) or DEFAULT_STREAM_MINUTES)

    return minutes


def served_bases(config: GatewayConfig) -> list[str]:
    return sorted(key for key in config.bases if key not in config.problems)


def gateway_id(kind: str) -> str:
    return f"{kind}-{uuid.uuid4().hex[:12]}"


REPORT_SECONDS = 10.0
STALE_POLICY = "gateway_stale_hours"
STREAM_POLICY = "stream_minutes"
HOLD_POLICY = "load_hold_minutes"
STREAM_MINUTES = "stream_minutes"
STALE_HOURS = "stale_hours"
DEFAULT_STALE_HOURS = 24.0
STALE_TEXT = (
    "this gateway has not heard from a coordinator for more than {hours} hours, so it answers no call until one "
    "answers it again"
)
REFUSED_TEXT = "a coordinator refused this gateway's token, so it answers no call until one accepts it"
FIRST_RETRY_SECONDS = 1.0
MAX_RETRY_SECONDS = 30.0
CHANGE_POLL_SECONDS = 0.5


class ConfigSource(Protocol):
    def current(self) -> GatewayConfig: ...

    def serving_problem(self) -> str | None: ...


class LocalConfig:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        store: ArtifactStore,
        settings: Settings,
        auth: AuthConfig,
        max_age: float = 1.0,
    ) -> None:
        self.sessions = sessions
        self.store = store
        self.settings = settings
        self.auth = auth
        self.max_age = max_age
        self.config = EMPTY
        self.built_at = 0.0
        self.lock = threading.Lock()

    def rebuild(self) -> GatewayConfig:
        with self.lock:
            with self.sessions() as session:
                advance_moves(session)
                session.commit()
                draft = build_config(session, self.store, self.settings, {}, self.auth)
                replicas = registered_replicas(session, draft.problems)
                config = build_config(session, self.store, self.settings, replicas, self.auth) if replicas else draft
            self.built_at = time.monotonic()
            if config.version != self.config.version:
                self.config = config
            return self.config

    def current(self) -> GatewayConfig:
        if self.max_age <= 0 or time.monotonic() - self.built_at > self.max_age:
            return self.rebuild()
        return self.config

    def serving_problem(self) -> str | None:
        return None

    async def wait_for_change(self, version: str, timeout: float) -> GatewayConfig:
        deadline = time.monotonic() + timeout
        current = await to_thread.run_sync(self.current)
        while current.version == version and not STOPPING.is_set() and (left := deadline - time.monotonic()) > 0:
            await anyio.sleep(min(CHANGE_POLL_SECONDS, left))
            current = await to_thread.run_sync(self.current)
        return current

    def refresh_forever(self, stop: threading.Event) -> None:
        while not stop.wait(self.max_age):
            try:
                self.rebuild()
            except Exception:
                log.exception("gateway config rebuild failed")


def nothing_to_report(_config: GatewayConfig) -> None:
    return None


def serving_text(config: GatewayConfig) -> str:
    if config.version == EMPTY.version:
        return "no routes yet"
    count = len(config.routes)
    return f"serving the {count} route{'' if count == 1 else 's'} it sent last"


class RemoteConfig:
    def __init__(
        self,
        fetch: Callable[[str, float], GatewayConfig | None],
        cache: Path,
        url: str,
        report: Callable[[GatewayConfig], None] = nothing_to_report,
    ) -> None:
        self.fetch = fetch
        self.cache = cache
        self.report = report
        self.link = CoordinatorLink(log, f"at {url}", "--coordinator-url", token=GATEWAY_KEY_ENV)
        self.config = GatewayConfig.from_json(cache.read_text()) if cache.exists() else EMPTY
        self.clock: Callable[[], float] = time.time
        self.heard = self.saved_heard()
        self.refused = False

    def saved_heard(self) -> float:
        try:
            return float(self.heard_file().read_text())
        except (OSError, ValueError):
            return self.config.built_at

    def heard_file(self) -> Path:
        return self.cache.with_name(f"{self.cache.name}.heard")

    def current(self) -> GatewayConfig:
        return self.config

    def serving_problem(self) -> str | None:
        if self.refused:
            return REFUSED_TEXT
        if self.config.version == EMPTY.version:
            return None
        hours = float(self.config.limits.get(STALE_HOURS) or DEFAULT_STALE_HOURS)
        if self.clock() - self.heard <= hours * 3600:
            return None
        return STALE_TEXT.format(hours=f"{hours:g}")

    def poll(self, wait: float) -> bool:
        fresh = self.fetch(self.config.version, wait)
        self.refused = False
        self.heard = self.clock()
        place(self.heard_file(), f"{self.heard}")
        if fresh is None or fresh.version == self.config.version:
            return False
        self.config = fresh
        place(self.cache, fresh.to_json())
        return True

    def follow(self, stop: threading.Event, wait: float = 25.0) -> None:
        delay = FIRST_RETRY_SECONDS
        while not stop.is_set():
            try:
                self.poll(wait)
                self.link.back()
                self.report(self.config)
                delay = FIRST_RETRY_SECONDS
            except Exception as error:
                self.refused = self.refused or token_refused(error)
                refused = refusal_of(error)
                if refused is not None:
                    self.link.tell(
                        logging.ERROR, f"the coordinator refused this gateway: {refused}; {serving_text(self.config)}"
                    )
                else:
                    self.link.lost(error, serving_text(self.config))
                stop.wait(delay)
                delay = min(delay * 2, MAX_RETRY_SECONDS)
