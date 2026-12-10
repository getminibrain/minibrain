import type { StatusDotState, Tone } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";
import type { NodeInfo, PoolInfo, ReplicaInfo } from "./parts";

const COMPARED = ["minibrain", "torch", "transformers", "peft"];

export type MachineRow = {
    node: NodeInfo;
    pool: PoolInfo;
    engines: ReplicaInfo[];
};

export type MachineFilters = {
    status: string[];
    pool: string[];
    role: string[];
    accelerator: string[];
    q: string;
};

export const STATUSES = [
    { value: "online", label: "Online" },
    { value: "draining", label: "Draining" },
    { value: "offline", label: "Offline" },
];

type MachineStatus = { label: string; tone: Tone; state: StatusDotState; active?: boolean };

export function busyOf(node: NodeInfo, engines: ReplicaInfo[]): boolean {
    return node.jobs.length > 0 || engines.length > 0;
}

export function machineStatus(node: NodeInfo, engines: ReplicaInfo[]): MachineStatus {
    if (node.state === "draining") {
        const busy = busyOf(node, engines);
        const label = busy ? "Draining" : "Drained";
        return {
            label: node.online ? label : `${label}, offline`,
            tone: "warning",
            state: busy && node.online ? "working" : "stopped",
            active: busy && node.online,
        };
    }
    return node.online
        ? { label: "Online", tone: "success", state: "ready" }
        : { label: "Offline", tone: "neutral", state: "stopped" };
}

export const ROLES = [
    { value: "coordinator", label: "Coordinator" },
    { value: "worker", label: "Worker" },
    { value: "gateway", label: "Gateway" },
    { value: "engine", label: "Engine" },
];

const MAIN_ROLES = ["coordinator", "worker", "engine", "gateway"];

const ROLE_NAMES: Record<string, string> = {
    coordinator: "Coordinator",
    worker: "Worker",
    engine: "Engine",
    gateway: "Gateway",
};

function roleTip(role: string, node: NodeInfo): string | null {
    if (role === "coordinator") {
        return "Coordinator: the UI, the API and the job queue";
    }
    if (role === "worker") {
        return node.serves === false
            ? "Worker started with --no-serve: runs jobs, never engines"
            : "Worker: runs jobs and engines";
    }
    if (role === "gateway") {
        return "Gateway: answers /v1 requests";
    }
    return node.roles.includes("worker") ? null : "Engine: serves a model";
}

export type RoleBadge = { label: string; tips: string[] };

export function roleBadge(node: NodeInfo): RoleBadge | null {
    const present = MAIN_ROLES.filter(
        (role) =>
            node.roles.includes(role) && !(role === "engine" && node.roles.includes("worker")),
    );
    if (present.length === 0) {
        return null;
    }
    const parts = present.flatMap((role, index) => {
        const name = index === 0 ? ROLE_NAMES[role] : ROLE_NAMES[role].toLowerCase();
        return role === "worker" && node.serves === false ? [name, "jobs only"] : [name];
    });
    const tips = present
        .map((role) => roleTip(role, node))
        .filter((tip): tip is string => tip !== null);
    return { label: parts.join(" · "), tips };
}

export function statusOf(node: NodeInfo): string {
    if (node.state === "draining") {
        return "draining";
    }
    return node.online ? "online" : "offline";
}

export function acceleratorOf(node: NodeInfo): string {
    if (node.gpus.length > 0) {
        return node.gpus[0].name;
    }
    return node.accelerator === "cpu" ? "CPU only" : node.accelerator_name || node.accelerator;
}

export type HardwareFacts = Pick<NodeInfo, "gpus" | "accelerator_name" | "ram_bytes">;

function hardwareParts(node: HardwareFacts): { device: string; memory: string | null } {
    if (node.gpus.length === 0) {
        return {
            device: node.accelerator_name || "CPU",
            memory: node.ram_bytes ? `${bytes(node.ram_bytes)} RAM` : null,
        };
    }
    const names = new Map<string, number>();
    for (const gpu of node.gpus) {
        names.set(gpu.name, (names.get(gpu.name) ?? 0) + 1);
    }
    const device = [...names.entries()]
        .map(([name, count]) => (count > 1 ? `${count} × ${name}` : name))
        .join(" + ");
    return { device, memory: bytes(node.gpus.reduce((sum, gpu) => sum + gpu.memory_bytes, 0)) };
}

export function hardwareText(node: HardwareFacts): string {
    const { device, memory } = hardwareParts(node);
    return memory ? `${device} · ${memory}` : device;
}

export function machineRows(pools: PoolInfo[]): MachineRow[] {
    return pools.flatMap((pool) =>
        [...pool.nodes]
            .sort((left, right) => Number(right.online) - Number(left.online))
            .map((node) => ({
                node,
                pool,
                engines: pool.engines.filter((engine) => engine.host === node.host),
            })),
    );
}

export function matches(row: MachineRow, filters: MachineFilters): boolean {
    const { node, pool } = row;
    const text = filters.q.trim().toLowerCase();
    return (
        (filters.status.length === 0 || filters.status.includes(statusOf(node))) &&
        (filters.pool.length === 0 || filters.pool.includes(pool.name)) &&
        (filters.role.length === 0 || node.roles.some((role) => filters.role.includes(role))) &&
        (filters.accelerator.length === 0 || filters.accelerator.includes(acceleratorOf(node))) &&
        (text === "" || node.host.toLowerCase().includes(text))
    );
}

function release(value: string): string {
    return value.split("+")[0];
}

function differences(
    versions: Record<string, string>,
    coordinator: Record<string, string>,
): string[] {
    return COMPARED.filter(
        (name) =>
            versions[name] &&
            coordinator[name] &&
            release(versions[name]) !== release(coordinator[name]),
    ).map((name) => `${name} ${versions[name]} (the coordinator has ${coordinator[name]})`);
}

export function versionDrift(node: NodeInfo, coordinator: Record<string, string>): string[] {
    return node.roles.includes("coordinator") ? [] : differences(node.versions ?? {}, coordinator);
}
