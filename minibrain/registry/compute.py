import platform
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from minibrain.auth.join_requests import approved_machines
from minibrain.models.hardware import LOCAL_LABEL, LOCAL_POOL, Hardware, NodeReport
from minibrain.registry.models import EngineReplica, Gateway, Node, Worker, now
from minibrain.registry.pool_settings import all_descriptions

NODE_FRESH = timedelta(minutes=2)
ENGINE_FRESH = timedelta(seconds=30)
GATEWAY_FRESH = timedelta(seconds=90)
FORGET_ENGINES = timedelta(hours=1)
FORGET_GATEWAYS = timedelta(hours=1)
FORGET_NODES = timedelta(days=7)
STOPPED = "stopped"
ACTIVE = "active"
DRAINING = "draining"
REMOVED = "removed"
GATEWAY_ROLE = "gateway"


class MachineRemovedError(Exception):
    pass


@dataclass(frozen=True)
class EngineReport:
    id: str
    pool: str
    host: str
    url: str
    base_model: str
    engine: str
    state: str
    hardware: dict[str, Any] = field(default_factory=dict)
    managed: bool = False
    in_flight: int = 0


@dataclass(frozen=True)
class GatewayReport:
    id: str
    host: str
    kind: str
    version: str
    routes: list[str]
    bases: list[str]
    address: str | None = None
    zone: str | None = None


@dataclass(frozen=True)
class PoolNode:
    id: str
    host: str
    roles: list[str]
    report: NodeReport
    seen_at: datetime | None
    online: bool
    state: str = ACTIVE
    working: bool | None = None
    serves: bool = True
    address: str | None = None

    @property
    def checked_in(self) -> bool:
        return self.online if self.working is None else self.working


@dataclass(frozen=True)
class Pool:
    name: str
    label: str
    nodes: list[PoolNode]
    engines: list[EngineReplica]
    description: str | None = None

    def machines(self) -> list[Hardware]:
        return [node.report.hardware(self.name) for node in self.nodes if node.online]


def node_id(pool: str, host: str) -> str:
    return f"{pool}/{host}"


def coordinator_node_id() -> str:
    return node_id(LOCAL_POOL, platform.node() or "localhost")


def pool_of_host(session: Session, host: str) -> str:
    found = select(Node.pool).where(Node.host == host).order_by(Node.seen_at.desc()).limit(1)
    return session.scalar(found) or LOCAL_POOL


def pool_label(name: str) -> str:
    return LOCAL_LABEL if name == LOCAL_POOL else name


def removed_message(pool: str, host: str) -> str:
    return f"An admin removed {host} from pool {pool}. Restart minibrain worker on {host} to join the pool again."


def record_node(
    session: Session,
    pool: str,
    host: str,
    role: str,
    hardware: dict[str, Any],
    rejoin: bool = False,
    address: str | None = None,
) -> Node:
    key = node_id(pool, host)
    node = session.get(Node, key) or Node(id=key, pool=pool, host=host, roles=[], hardware={}, state=ACTIVE)
    if node.state == REMOVED:
        if not rejoin:
            raise MachineRemovedError(removed_message(pool, host))
        node.state = ACTIVE
        node.roles = []
    if hardware:
        node.hardware = hardware
    if role not in node.roles:
        node.roles = [*node.roles, role]
    if address:
        node.address = address
    node.seen_at = now()
    session.add(node)
    return node


def record_engine(session: Session, report: EngineReport) -> EngineReplica:
    node = record_node(session, report.pool, report.host, "engine", report.hardware)
    replica = session.get(EngineReplica, report.id) or EngineReplica(id=report.id)
    replica.node_id = node.id
    replica.pool = report.pool
    replica.base_model = report.base_model
    replica.engine = report.engine
    replica.url = report.url
    replica.state = report.state
    replica.managed = report.managed
    replica.in_flight = report.in_flight
    replica.seen_at = now()
    session.add(replica)
    return replica


def live_engines(session: Session) -> list[EngineReplica]:
    fresh = EngineReplica.seen_at >= now() - ENGINE_FRESH
    query = select(EngineReplica).where(fresh, EngineReplica.state != STOPPED).order_by(EngineReplica.id)
    return list(session.scalars(query))


def replica_host(replica: EngineReplica) -> str:
    return replica.node_id.split("/", 1)[-1]


def engines_by_base(session: Session) -> dict[str, list[EngineReplica]]:
    found: dict[str, list[EngineReplica]] = {}
    for replica in live_engines(session):
        found.setdefault(replica.base_model, []).append(replica)
    return found


def record_gateway(session: Session, report: GatewayReport) -> Gateway:
    gateway = session.get(Gateway, report.id) or Gateway(id=report.id)
    gateway.host = report.host
    gateway.kind = report.kind
    gateway.version = report.version
    gateway.routes = sorted(report.routes)
    gateway.bases = sorted(report.bases)
    gateway.address = report.address
    gateway.zone = report.zone
    gateway.seen_at = now()
    session.add(gateway)
    return gateway


def live_gateways(session: Session) -> list[Gateway]:
    query = select(Gateway).where(Gateway.seen_at >= now() - GATEWAY_FRESH).order_by(Gateway.id)
    return list(session.scalars(query))


def known_gateways(session: Session) -> list[Gateway]:
    return list(session.scalars(select(Gateway).order_by(Gateway.host, Gateway.id)))


def forget_stale(session: Session) -> None:
    moment = now()
    stale = EngineReplica.seen_at < moment - FORGET_ENGINES
    session.execute(delete(EngineReplica).where(stale, EngineReplica.failed_at.is_(None)))
    session.execute(delete(Gateway).where(Gateway.seen_at < moment - FORGET_GATEWAYS))
    approved = approved_machines(session)
    stale = session.execute(select(Node.id, Node.pool, Node.host).where(Node.seen_at < moment - FORGET_NODES))
    forgotten = [key for key, pool, host in stale if (pool, host) not in approved]
    session.execute(delete(Node).where(Node.id.in_(forgotten)))


def jobs_only(session: Session) -> set[str]:
    latest: dict[str, tuple[datetime, bool]] = {}
    for pool, host, serves, seen in session.execute(select(Worker.pool, Worker.host, Worker.serves, Worker.seen_at)):
        key = node_id(pool, host)
        if key not in latest or seen > latest[key][0]:
            latest[key] = (seen, serves)
    return {key for key, (_seen, serves) in latest.items() if not serves}


def with_gateway(roles: list[str], host: str, gateways: set[str]) -> list[str]:
    return [*roles, GATEWAY_ROLE] if host in gateways and GATEWAY_ROLE not in roles else roles


def pools(session: Session, local: NodeReport) -> list[Pool]:
    moment = now()
    nodes: dict[str, list[PoolNode]] = {LOCAL_POOL: []}
    coordinator_id = node_id(LOCAL_POOL, local.host)
    coordinator_roles = ["coordinator"]
    coordinator_works = False
    gateways = {gateway.host for gateway in live_gateways(session)}
    no_serve = jobs_only(session)
    for node in session.scalars(select(Node).order_by(Node.pool, Node.host)):
        online = node.seen_at >= moment - NODE_FRESH
        if node.id == coordinator_id:
            coordinator_roles += [role for role in node.roles if role not in coordinator_roles]
            coordinator_works = online
            continue
        if node.state == REMOVED:
            continue
        report = NodeReport.from_dict(node.hardware | {"host": node.host})
        roles = with_gateway(list(node.roles), node.host, gateways)
        nodes.setdefault(node.pool, []).append(
            PoolNode(
                node.id,
                node.host,
                roles,
                report,
                node.seen_at,
                online,
                node.state,
                serves=node.id not in no_serve,
                address=node.address,
            )
        )
    nodes[LOCAL_POOL].insert(
        0,
        PoolNode(
            coordinator_id,
            local.host,
            with_gateway(coordinator_roles, local.host, gateways),
            local,
            None,
            True,
            working=coordinator_works,
            serves=coordinator_id not in no_serve,
        ),
    )
    engines: dict[str, list[EngineReplica]] = {}
    for replica in live_engines(session):
        engines.setdefault(replica.pool, []).append(replica)
    names = sorted(nodes.keys() | engines.keys(), key=lambda name: (name != LOCAL_POOL, name))
    described = all_descriptions(session)
    return [
        Pool(name, pool_label(name), nodes.get(name, []), engines.get(name, []), described.get(name)) for name in names
    ]


def held_hosts(session: Session, pool: str) -> set[str]:
    return set(session.scalars(select(Node.host).where(Node.pool == pool, Node.state != ACTIVE)))


def node_state(session: Session, pool: str, host: str) -> str:
    node = session.get(Node, node_id(pool, host))
    return node.state if node is not None else ACTIVE


def find_pool(found: list[Pool], name: str | None) -> Pool:
    return next((pool for pool in found if pool.name == name), found[0])
