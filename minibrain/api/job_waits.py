from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from minibrain.api.card_export import duration
from minibrain.api.schemas import JobWait, PoolState, PoolWait, ServedModel, WaitLine
from minibrain.api.served import served_models
from minibrain.jobs.checkpoints import place_of
from minibrain.ml.planner import gigabytes
from minibrain.models.gpu_book import GpuBook, engine_holder, job_fit, job_holds, job_need, roomiest
from minibrain.models.gpus import WHOLE, Hold, holders_of, room_bytes, shared, slot_model, taken_bytes
from minibrain.models.hardware import LOCAL_POOL, NodeReport
from minibrain.models.ram import holders_text, job_ram, models_in_ram, ram_free, ram_holds
from minibrain.models.train_facts import TRAINER_ROLE
from minibrain.registry.compute import NODE_FRESH, REMOVED, held_hosts, node_id
from minibrain.registry.models import Job, JobStatus, Node, Worker, now
from minibrain.registry.pool_settings import (
    ANY,
    NOUNS,
    TRAINING,
    TRAINING_KINDS,
    all_workloads,
    used_for,
    workload_of_job,
)
from minibrain.wording import plural

NEXT, WAITS, SHORT, CLOSED, OFFLINE = range(5)
STATES: tuple[PoolState, ...] = ("next", "waits", "short", "closed", "offline")
Served = dict[tuple[str, str], list[ServedModel]]


@dataclass(frozen=True)
class Room:
    fits: bool
    free: int | None = None
    needs: int | None = None
    holders: str = ""
    gpus: int = 1


@dataclass(frozen=True)
class Reason:
    rank: int
    text: str
    before: str
    after: str = ""


@dataclass(frozen=True)
class Asked:
    session: Session
    book: GpuBook
    job: Job
    moment: datetime
    served: Served
    busy: frozenset[str]


def ahead_text(ahead: int) -> str:
    return f" · {plural(ahead, 'job')} ahead" if ahead else ""


def served_name(item: ServedModel) -> str:
    return item.name if item.version is None else f"{item.name} v{item.version}"


def live_names(found: list[ServedModel]) -> str:
    names = [served_name(item) for item in found]
    if len(names) == 1:
        return f"live model {names[0]}"
    return f"live models {', '.join(names[:-1])} and {names[-1]}"


def engine_name(served: Served, pool: str, key: str) -> str:
    found = served.get((pool, key))
    return live_names(found) if found else engine_holder(key)


def named_holds(asked: Asked, pool: str, node: str) -> list[Hold]:
    grants = sorted(asked.book.engine_grants(asked.session, node).items())
    engines = [
        hold for slot, grant in grants for hold in grant.holds(engine_name(asked.served, pool, slot_model(slot)), slot)
    ]
    return engines + job_holds(asked.session, node)


def report_of(session: Session, pool: str, host: str) -> NodeReport:
    node = session.get(Node, node_id(pool, host))
    hardware = node.hardware if node is not None and node.hardware else {}
    return NodeReport.from_dict(hardware | {"host": host})


def ram_room(asked: Asked, report: NodeReport, node: str) -> Room:
    need = job_ram(asked.session, asked.job, report)
    if need is None:
        return Room(True)
    holds = ram_holds(asked.session, report, node, asked.book.ram_engines(node))
    free = ram_free(report, holds)
    fits = need <= free
    return Room(fits, max(0, free), need, "" if fits else holders_text(holds))


def machine_room(asked: Asked, pool: str, host: str) -> Room:
    report = report_of(asked.session, pool, host)
    if models_in_ram(report):
        return ram_room(asked, report, node_id(pool, host))
    if not asked.job.needs_gpu or not shared(report):
        return Room(True)
    node = node_id(pool, host)
    holds = named_holds(asked, pool, node)
    need = job_need(asked.session, asked.job, report)
    sharing = asked.book.sharing(asked.session) and need.devices == 1
    taken = taken_bytes(report, holds)
    room = [free if sharing or taken[index] == 0 else 0 for index, free in enumerate(room_bytes(report, holds))]
    device = roomiest(room)
    yielding = asked.book.yielding(asked.session, asked.book.sizes(asked.session, pool), "", WHOLE, holds)
    fits = job_fit(report, holds, need, sharing, False, yielding) is not None
    return Room(fits, max(0, room[device]), need.peak, "" if fits else holders_of(device, holds), need.devices)


def roomiest_of(rooms: list[Room]) -> Room | None:
    known = [room for room in rooms if room.free is not None]
    return max(known, key=lambda room: (room.fits, room.free or 0), default=None)


def online_workers(asked: Asked, pool: str) -> list[Worker]:
    fresh = Worker.seen_at >= asked.moment - NODE_FRESH
    held = held_hosts(asked.session, pool)
    found = asked.session.scalars(select(Worker).where(Worker.pool == pool, fresh).order_by(Worker.id))
    return [worker for worker in found if worker.host not in held]


def ahead_of(asked: Asked, pool: str, workloads: frozenset[str], kinds: list[str]) -> int:
    job = asked.job
    earlier = or_(Job.priority > job.priority, and_(Job.priority == job.priority, Job.id < job.id))
    query = select(func.count(Job.id)).where(
        Job.status == JobStatus.QUEUED,
        Job.run_after <= asked.moment,
        Job.kind.in_(kinds),
        or_(Job.pool.is_(None), Job.pool == pool),
        earlier,
    )
    if TRAINING not in workloads:
        query = query.where(Job.kind.not_in(TRAINING_KINDS))
    return asked.session.scalar(query) or 0


@dataclass(frozen=True)
class Seen:
    workloads: frozenset[str]
    workers: list[Worker]
    takers: list[Worker]
    rooms: dict[str, Room]
    ahead: int


NO_WORKER = Reason(OFFLINE, "No worker online", "No worker online in pool ")
NOT_TAKEN = Reason(
    OFFLINE, "No online worker takes this kind of job", "No online worker in pool ", " takes this kind of job"
)


def short_reason(room: Room, tail: str) -> Reason:
    amount = gigabytes(room.needs or 0)
    asked = f"{room.gpus} idle GPUs with {amount} each" if room.gpus > 1 else amount
    needs = f"needs {asked}, {gigabytes(room.free or 0)} free{room.holders}"
    return Reason(SHORT, f"{needs[0].upper()}{needs[1:]}{tail}", "Pool ", f": {needs}{tail}")


def placed_reason(asked: Asked, seen: Seen) -> Reason:
    tail = ahead_text(seen.ahead)
    fitting = {host for host, room in seen.rooms.items() if room.fits}
    closest = roomiest_of(list(seen.rooms.values()))
    if not fitting and closest is not None:
        return short_reason(closest, tail)
    idle = {worker.host for worker in seen.takers if worker.id not in asked.busy}
    if seen.ahead or not fitting & idle:
        what = "a GPU" if asked.job.needs_gpu else "a worker"
        return Reason(WAITS, f"Waiting for {what}{tail}", f"Waiting for {what} in pool ", tail)
    return Reason(NEXT, "Would start here next", "Starts next in pool ")


def reason_of(asked: Asked, seen: Seen) -> Reason:
    workload = workload_of_job(asked.job.kind)
    if workload is not None and workload not in seen.workloads:
        used = used_for(seen.workloads)
        return Reason(CLOSED, f"Used for {used}", "Pool ", f" is used for {used}")
    if not seen.workers:
        return NO_WORKER
    if not seen.takers:
        return NOT_TAKEN
    return placed_reason(asked, seen)


def pool_wait(asked: Asked, pool: str, workloads: frozenset[str]) -> tuple[PoolWait, Reason]:
    workers = online_workers(asked, pool)
    takers = [worker for worker in workers if asked.job.kind in (worker.kinds or [])]
    hosts = sorted({worker.host for worker in takers})
    kinds = sorted({kind for worker in takers for kind in worker.kinds or []})
    ahead = ahead_of(asked, pool, workloads, kinds) if takers else 0
    rooms = {host: machine_room(asked, pool, host) for host in hosts}
    reason = reason_of(asked, Seen(workloads, workers, takers, rooms, ahead))
    shown = roomiest_of(list(rooms.values()))
    wait = PoolWait(
        pool=pool,
        machines=len(hosts),
        free_bytes=shown.free if shown is not None else None,
        needs_bytes=shown.needs if shown is not None else None,
        ahead=ahead,
        state=STATES[reason.rank],
        reason=reason.text,
    )
    return wait, reason


def worker_pools(session: Session) -> list[str]:
    nodes = session.scalars(select(Node).where(Node.state != REMOVED))
    found = {node.pool for node in nodes if TRAINER_ROLE in (node.roles or [])} | {LOCAL_POOL}
    return sorted(found, key=lambda name: (name != LOCAL_POOL, name))


def candidate_pools(session: Session, job: Job, uses: dict[str, frozenset[str]]) -> list[str]:
    if job.pool is not None:
        return [job.pool]
    workload = workload_of_job(job.kind)
    return [pool for pool in worker_pools(session) if workload is None or workload in uses.get(pool, ANY)]


def used_pools(job: Job) -> str:
    workload = workload_of_job(job.kind)
    return "pool" if workload is None else f"pool used for {NOUNS[workload]}"


def pinned_line(job: Job, moment: datetime) -> WaitLine | None:
    if job.pinned_node is None or (job.pinned_until is not None and job.pinned_until <= moment):
        return None
    pool, host = place_of(job.pinned_node)
    after = f": waiting for {host}, where its checkpoint is"
    if job.pinned_until is not None:
        after += f"; any machine in {duration((job.pinned_until - moment).total_seconds())}"
    return WaitLine(before="Pool ", pool=pool, after=after)


def summary(job: Job, moment: datetime, rows: list[tuple[PoolWait, Reason]]) -> WaitLine:
    if job.run_after > moment:
        return WaitLine(before=f"Retrying in {duration((job.run_after - moment).total_seconds())}")
    pinned = pinned_line(job, moment)
    if pinned is not None:
        return pinned
    if not rows:
        return WaitLine(before=f"No {used_pools(job)}")
    wait, reason = min(rows, key=lambda row: (row[1].rank, row[0].ahead, -(row[0].free_bytes or 0)))
    if len(rows) > 1 and all(found == NO_WORKER for _, found in rows):
        return WaitLine(before=f"No worker online in any {used_pools(job)}")
    return WaitLine(before=reason.before, pool=wait.pool, after=reason.after)


def busy_workers(session: Session) -> frozenset[str]:
    running = select(Job.lease_owner).where(Job.status == JobStatus.RUNNING, Job.lease_owner.is_not(None))
    return frozenset(owner for owner in session.scalars(running) if owner)


def job_wait(session: Session, book: GpuBook, job: Job) -> JobWait | None:
    if job.status != JobStatus.QUEUED:
        return None
    moment = now()
    uses = all_workloads(session)
    served = served_models(session) if job.needs_gpu else {}
    asked = Asked(session, book, job, moment, served, busy_workers(session))
    with book.lock:
        rows = [pool_wait(asked, pool, uses.get(pool, ANY)) for pool in candidate_pools(session, job, uses)]
    return JobWait(automatic=job.pool is None, line=summary(job, moment, rows), pools=[wait for wait, _ in rows])
