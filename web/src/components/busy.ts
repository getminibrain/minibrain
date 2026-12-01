import type { components } from "~/api/schema";
import { bytes } from "~/lib/time";

type NodeInfo = components["schemas"]["NodeInfo"];
type NodeJob = components["schemas"]["NodeJob"];

export const HIGH_SHARE = 0.9;
export const SUSTAIN_MS = 60_000;
export const LOW_DISK_BYTES = 10 * 1024 ** 3;

export type Pressure = {
    host: string;
    reason: string;
    work: string | null;
    rank: number;
    disk: boolean;
};

type Reading = { key: string; share: number; reason: string; sustained: boolean };

const JOB_WORDS: Record<string, string> = {
    train: "training",
    eval: "scoring",
    judge: "judging",
    general: "checking general ability",
    export: "exporting",
    download: "downloading",
    import: "importing",
};

function jobText(job: NodeJob): string {
    const verb = JOB_WORDS[job.kind] ?? job.kind;
    const name = job.model_name ?? job.model;
    if (!name) {
        return verb;
    }
    return job.version === null ? `${verb} ${name}` : `${verb} ${name} v${job.version}`;
}

export function workText(jobs: NodeJob[]): string | null {
    if (jobs.length === 0) {
        return null;
    }
    const first = jobText(jobs[0]);
    return jobs.length === 1 ? first : `${first} and ${jobs.length - 1} more`;
}

function readings(node: NodeInfo): Reading[] {
    const found: Reading[] = [];
    const cpu = node.metrics?.cpu_percent;
    if (typeof cpu === "number") {
        found.push({
            key: "cpu",
            share: cpu / 100,
            reason: `CPU ${Math.round(cpu)}%`,
            sustained: true,
        });
    }
    const used = node.metrics?.ram_used_bytes;
    const total = node.metrics?.ram_total_bytes;
    if (typeof used === "number" && typeof total === "number" && total > 0) {
        found.push({
            key: "ram",
            share: used / total,
            reason: `Memory ${Math.round((used / total) * 100)}%`,
            sustained: true,
        });
    }
    for (const disk of node.disks ?? []) {
        const free = disk.free_bytes;
        const size = disk.total_bytes;
        if (
            typeof free === "number" &&
            typeof size === "number" &&
            size > 0 &&
            free < LOW_DISK_BYTES
        ) {
            found.push({
                key: `disk:${disk.path}`,
                share: 1,
                reason: `Disk ${bytes(free)} free`,
                sustained: false,
            });
        }
    }
    return found;
}

function distinctOnline(nodes: NodeInfo[]): NodeInfo[] {
    const byHost = new Map<string, NodeInfo>();
    for (const node of nodes) {
        if (!node.online) {
            continue;
        }
        const seen = byHost.get(node.host);
        byHost.set(node.host, seen ? { ...seen, jobs: [...seen.jobs, ...node.jobs] } : node);
    }
    return [...byHost.values()];
}

export function pressures(nodes: NodeInfo[], since: Map<string, number>, now: number): Pressure[] {
    const high = new Set<string>();
    const found: Pressure[] = [];
    for (const node of distinctOnline(nodes)) {
        const over = readings(node).filter((reading) => reading.share >= HIGH_SHARE);
        const held = over.filter((reading) => {
            const key = `${node.host}:${reading.key}`;
            high.add(key);
            const first = since.get(key) ?? now;
            since.set(key, first);
            return !reading.sustained || now - first >= SUSTAIN_MS;
        });
        if (held.length > 0) {
            found.push({
                host: node.host,
                reason: held.map((reading) => reading.reason).join(" · "),
                work: workText(node.jobs),
                rank: Math.max(...held.map((reading) => reading.share)),
                disk: held.every((reading) => !reading.sustained),
            });
        }
    }
    for (const key of [...since.keys()]) {
        if (!high.has(key)) {
            since.delete(key);
        }
    }
    return found.sort((left, right) => right.rank - left.rank);
}
