import type { GaugeBasis, GaugeSegment } from "~/components/UsageGauge";
import type { Tone } from "~/components/models/StatusText";
import { jobHref, modelPageHref, modelVersionHref } from "~/lib/modelLinks";
import type { NodeInfo, ReplicaInfo } from "./parts";

export type NodeJob = NodeInfo["jobs"][number];
export type RecentJob = NonNullable<NodeInfo["recent"]>[number];
export type Served = ReplicaInfo["serves"][number];

export const MEMORY_LABELS: Record<string, string> = {
    cuda: "GPU memory",
    rocm: "GPU memory",
    xpu: "GPU memory",
    mps: "unified memory",
};

export function hasGpuMemory(node: NodeInfo): boolean {
    return node.accelerator !== "cpu";
}

export const ENGINE_LABELS: Record<string, string> = {
    sglang: "SGLang",
    vllm: "vLLM",
    mlx: "MLX",
    transformers: "Transformers",
    llamacpp: "llama.cpp",
};

export const ENGINE_DOING: Record<string, string> = {
    loading: "Loading",
    fetching: "Fetching weights for",
    failed: "Engine failed for",
};

export type EngineState = { label: string; tone: Tone; active: boolean };

const ENGINE_STATES: Record<string, EngineState> = {
    ready: { label: "Ready", tone: "success", active: false },
    loading: { label: "Loading", tone: "info", active: true },
    fetching: { label: "Fetching weights", tone: "info", active: true },
    failed: { label: "Failed", tone: "destructive", active: false },
    fetch_failed: { label: "Fetch failed", tone: "destructive", active: false },
};

const STATE_RANK = ["failed", "fetch_failed", "fetching", "loading", "ready"];

export function engineState(state: string): EngineState {
    return ENGINE_STATES[state] ?? ENGINE_STATES.loading;
}

export function worstKey(engines: ReplicaInfo[]): string {
    const states = engines.map((engine) => engine.state);
    return STATE_RANK.find((state) => states.includes(state)) ?? states[0] ?? "loading";
}

export function worstState(engines: ReplicaInfo[]): EngineState {
    return engineState(worstKey(engines));
}

export const SLOW_ON_MAC =
    "Transformers is the slow fallback on a Mac. Install the mlx extra on this machine (uv tool install 'minibrain[mlx]') and redeploy to serve with MLX.";

export function slowOnMac(engine: string, accelerator: string): boolean {
    return engine === "transformers" && accelerator === "mps";
}

export function engineLabel(engine: string): string {
    return ENGINE_LABELS[engine] ?? engine;
}

export function versioned(name: string, version: number | null | undefined): string {
    return version === null || version === undefined ? name : `${name} v${version}`;
}

export function servedHref(served: Served): string {
    return served.version === null || served.version === undefined
        ? modelPageHref(served.model)
        : modelVersionHref(served.model, served.version);
}

export function jobLink(job: {
    id: number;
    kind: string;
    model: string | null;
    version: number | null;
}): string {
    if (job.kind === "train" && job.model && job.version !== null && job.version !== undefined) {
        return modelVersionHref(job.model, job.version);
    }
    return jobHref(job);
}

export function jobSubject(job: {
    id: number;
    model: string | null;
    model_name: string | null;
    version: number | null;
}): string {
    return versioned(job.model_name ?? job.model ?? `job ${job.id}`, job.version);
}

export function memorySegments(node: NodeInfo, engines: ReplicaInfo[]): GaugeSegment[] {
    const served = engines
        .filter((engine) => engine.state !== "failed")
        .flatMap((engine) => [
            {
                key: `weights-${engine.id}`,
                label: `${engine.base_model} weights`,
                kind: "weights" as const,
                bytes: engine.weights_bytes ?? 0,
            },
            ...engine.serves
                .filter((item) => item.adapter_bytes)
                .map((item) => ({
                    key: `adapter-${engine.id}-${item.model}`,
                    label: `${versioned(item.name, item.version)} adapter`,
                    kind: "adapters" as const,
                    bytes: item.adapter_bytes ?? 0,
                })),
        ]);
    const training = node.jobs
        .filter((job) => job.memory_bytes)
        .map((job) => ({
            key: `job-${job.id}`,
            label: `Training ${jobSubject(job)}`,
            kind: "training" as const,
            bytes: job.memory_bytes ?? 0,
        }));
    return [...served, ...training];
}

export type MemoryView = {
    basis: GaugeBasis;
    capacity: number;
    used: number;
    segments: GaugeSegment[];
};

export function measuredView(node: NodeInfo): MemoryView | null {
    const metrics = node.online ? node.metrics : null;
    const total = metrics?.memory_total_bytes;
    const used = metrics?.memory_used_bytes;
    if (!total || used === null || used === undefined) {
        return null;
    }
    return {
        basis: "measured",
        capacity: total,
        used,
        segments: [{ key: "measured", kind: "measured", label: "In use, measured", bytes: used }],
    };
}

export function estimatedView(node: NodeInfo, engines: ReplicaInfo[]): MemoryView | null {
    const total = node.usable_bytes;
    if (!node.online || !total || !hasGpuMemory(node)) {
        return null;
    }
    const segments = memorySegments(node, engines);
    return {
        basis: "estimated",
        capacity: total,
        used: segments.reduce((sum, segment) => sum + segment.bytes, 0),
        segments,
    };
}

export function memoryView(node: NodeInfo, engines: ReplicaInfo[]): MemoryView | null {
    return measuredView(node) ?? estimatedView(node, engines);
}
