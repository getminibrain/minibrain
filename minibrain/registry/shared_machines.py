from dataclasses import dataclass

from minibrain.models.hardware import MachineIdentity, NodeReport
from minibrain.registry.compute import Pool, PoolNode


@dataclass(frozen=True)
class Placed:
    pool: str
    node: PoolNode


@dataclass(frozen=True)
class Sharing:
    placed: Placed
    together: list[Placed]

    @property
    def pools(self) -> list[str]:
        return sorted(member.pool for member in self.together)


def reported(report: NodeReport) -> bool:
    return bool(report.system) and report.cpu_count > 0 and report.ram_bytes is not None


def by_machine(found: list[Pool]) -> list[list[Placed]]:
    machines: dict[MachineIdentity, list[Placed]] = {}
    for pool in found:
        for node in pool.nodes:
            if node.checked_in and reported(node.report):
                machines.setdefault(node.report.machine_identity(), []).append(Placed(pool.name, node))
    return [members for members in machines.values() if len(members) > 1]


def shared_machines(found: list[Pool]) -> list[Sharing]:
    sharing = []
    for members in by_machine(found):
        for placed in members:
            together = [other for other in members if placed.node.report.shares_gpus_with(other.node.report)]
            if len(together) > 1:
                sharing.append(Sharing(placed, together))
    return sharing
