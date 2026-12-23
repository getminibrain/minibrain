import { Button, NumberField, type PickOption, PickSelect, Tip } from "obp-ui";
import type { Placement } from "~/api/client";
import { FormRow } from "~/components/FormRows";
import { PoolLink } from "~/components/PoolLink";

export type GpuClass = "always_on" | "fixed" | "on_demand";

export type GpuChoice = {
    gpuClass: GpuClass | null;
    memoryGb: number | null;
    longest: number | null;
};

export const NO_CHOICE: GpuChoice = { gpuClass: null, memoryGb: null, longest: null };

const GIB = 1024 ** 3;
const LEAST_TOKENS = 512;
const TOKEN_STEP = 256;

export const CLASS_LABELS: Record<GpuClass, string> = {
    always_on: "Always on",
    fixed: "Fixed",
    on_demand: "On demand",
};

const CLASS_TEXT: Record<GpuClass, string> = {
    always_on: "Whole GPUs, never unloaded.",
    fixed: "Reserves the memory below on a shared GPU, never unloaded.",
    on_demand:
        "Packed at its smallest size, and unloaded when a model or job needs room, least recently used first.",
};

type Sizing = NonNullable<Placement["sizing"]>;

export type GpuPlan = {
    gpuClass: GpuClass;
    sized: boolean;
    longest: number;
    least: number;
    memory: number;
    largest: number | null;
    blocked: string | null;
    fits: number | null;
};

function gb(value: number): string {
    return `${(value / GIB).toFixed(1)} GB`;
}

function tokens(value: number): string {
    return value.toLocaleString("en-US");
}

function poolOf(placement: Placement | undefined, target: string | null) {
    return placement?.pools.find((pool) => pool.name === target);
}

function staying(placement: Placement | undefined, target: string | null): boolean {
    return Boolean(placement?.pool && placement.pool === target);
}

export function currentClass(
    placement: Placement | undefined,
    target: string | null,
): GpuClass | null {
    const current = placement?.sizing?.gpu_class ?? null;
    if (current) {
        return current;
    }
    return poolOf(placement, target)?.gpu?.default_class ?? null;
}

function least(sizing: Sizing, longest: number): number {
    return Math.max(sizing.floor_bytes, sizing.serving_bytes + sizing.kv_bytes_per_token * longest);
}

function longestIn(sizing: Sizing, memory: number): number {
    if (sizing.kv_bytes_per_token <= 0) {
        return sizing.context_tokens;
    }
    const fits = Math.floor(Math.max(0, memory - sizing.serving_bytes) / sizing.kv_bytes_per_token);
    return Math.min(sizing.context_tokens, Math.floor(fits / TOKEN_STEP) * TOKEN_STEP);
}

function requestsIn(sizing: Sizing, memory: number, length: number): number {
    const each = sizing.kv_bytes_per_token * Math.max(1, length);
    return each > 0 ? Math.floor(Math.max(0, memory - sizing.serving_bytes) / each) : 0;
}

export function gpuPlan(
    placement: Placement | undefined,
    target: string | null,
    choice: GpuChoice,
): GpuPlan | null {
    const sizing = placement?.sizing;
    const gpuClass = choice.gpuClass ?? currentClass(placement, target);
    if (!sizing || !gpuClass) {
        return null;
    }
    const kept = staying(placement, target);
    const longest =
        choice.longest ?? (kept ? sizing.longest_request : null) ?? sizing.context_tokens;
    const floor = least(sizing, longest);
    const asked = choice.memoryGb ?? (kept ? sizing.memory_gb : null);
    const memory = gpuClass === "fixed" && asked ? Math.max(asked * GIB, 0) : floor;
    const sized = gpuClass !== "always_on" && sizing.sharing;
    const largest = poolOf(placement, target)?.gpu?.largest_bytes ?? null;
    let blocked: string | null = null;
    let fits: number | null = null;
    if (gpuClass === "fixed" && !sizing.sharing) {
        blocked = poolOf(placement, target)?.gpu?.fixed ?? "Fixed needs GPU sharing.";
    } else if (gpuClass === "always_on" && poolOf(placement, target)?.gpu?.always_on && !kept) {
        blocked = poolOf(placement, target)?.gpu?.always_on ?? null;
    } else if (gpuClass === "fixed" && memory < floor) {
        blocked = `Fixed needs at least ${gb(floor)}: the weights, the engine's own memory and one request of ${tokens(longest)} tokens.`;
    } else if (sized && largest !== null && Math.max(memory, floor) > largest) {
        fits = longestIn(sizing, largest);
        blocked = `Needs ${gb(Math.max(memory, floor))} on one GPU, and the largest here has ${gb(largest)}.`;
    }
    return { gpuClass, sized, longest, least: floor, memory, largest, blocked, fits };
}

export function gpuBody(
    placement: Placement | undefined,
    target: string | null,
    choice: GpuChoice,
): { gpu_class?: GpuClass; memory_gb?: number | null; longest_request?: number | null } {
    const plan = gpuPlan(placement, target, choice);
    if (!plan) {
        return {};
    }
    const sized =
        plan.gpuClass === "always_on" ? {} : { longest_request: choice.longest ?? undefined };
    const memory = plan.gpuClass === "fixed" ? { memory_gb: choice.memoryGb ?? undefined } : {};
    return { gpu_class: plan.gpuClass, ...sized, ...memory };
}

export function gpuChanged(
    placement: Placement | undefined,
    target: string | null,
    choice: GpuChoice,
): boolean {
    const sizing = placement?.sizing;
    if (!sizing?.gpu_class || !staying(placement, target)) {
        return false;
    }
    const gpuClass = choice.gpuClass ?? sizing.gpu_class;
    return (
        gpuClass !== sizing.gpu_class ||
        (choice.longest !== null && choice.longest !== sizing.longest_request) ||
        (choice.memoryGb !== null && choice.memoryGb !== sizing.memory_gb)
    );
}

function holdsText(sizing: Sizing, plan: GpuPlan): string {
    const longest = requestsIn(sizing, plan.memory, plan.longest);
    const typical = sizing.typical;
    const tail = "More wait in a queue.";
    if (!typical) {
        return `${gb(plan.memory)}: ${longest} of the longest ${tokens(plan.longest)} tokens at once, or more shorter ones. ${tail}`;
    }
    const many = requestsIn(sizing, plan.memory, typical.median_tokens);
    return `${gb(plan.memory)}: about ${many} requests of a typical ${tokens(typical.median_tokens)} tokens at once, or ${longest} of the longest ${tokens(plan.longest)}. ${tail}`;
}

function classOptions(placement: Placement, target: string | null): PickOption[] {
    const gpu = poolOf(placement, target)?.gpu;
    const kept = staying(placement, target);
    const sharing = placement.sizing?.sharing ?? false;
    return (Object.keys(CLASS_LABELS) as GpuClass[]).map((value) => ({
        value,
        label: CLASS_LABELS[value],
        description: CLASS_TEXT[value],
        meta:
            value === "always_on" && gpu?.always_on && !kept
                ? "No free GPU"
                : value === "fixed" && !sharing
                  ? "GPU sharing is off"
                  : value === gpu?.default_class && !kept
                    ? "Default"
                    : undefined,
        disabled:
            (value === "always_on" && Boolean(gpu?.always_on) && !kept) ||
            (value === "fixed" && !sharing),
    }));
}

function EngineNote({ placement, modelKey }: { placement: Placement; modelKey: string }) {
    const engine = placement.sizing?.engine;
    if (!engine || engine.set_by_key === modelKey) {
        return null;
    }
    return (
        <span className="text-sm text-muted-foreground">
            {`Shares its engine with ${engine.set_by}, which makes the engine ${CLASS_LABELS[engine.gpu_class]}.`}
        </span>
    );
}

export function GpuClassRows({
    placement,
    target,
    choice,
    onChange,
    modelKey,
}: {
    placement: Placement | undefined;
    target: string | null;
    choice: GpuChoice;
    onChange: (choice: GpuChoice) => void;
    modelKey: string;
}) {
    const sizing = placement?.sizing;
    const plan = gpuPlan(placement, target, choice);
    if (!placement || !sizing || !plan || !target) {
        return null;
    }
    const gpu = poolOf(placement, target)?.gpu;
    const reason =
        gpu && plan.gpuClass === gpu.default_class && !staying(placement, target)
            ? gpu.default_reason
            : null;
    const typical = sizing.typical;
    return (
        <>
            <FormRow id="deploy-gpu-class" label="GPU class" align="start">
                <PickSelect
                    id="deploy-gpu-class"
                    compact
                    value={plan.gpuClass}
                    options={classOptions(placement, target)}
                    onChange={(next) => onChange({ ...choice, gpuClass: next as GpuClass })}
                />
                {(reason || (plan.gpuClass === "on_demand" && !sizing.sharing)) && (
                    <span className="text-sm text-muted-foreground">
                        {[
                            reason,
                            plan.gpuClass === "on_demand" &&
                                !sizing.sharing &&
                                "With GPU sharing off it takes a whole GPU.",
                        ]
                            .filter(Boolean)
                            .join(" ")}
                    </span>
                )}
                <EngineNote placement={placement} modelKey={modelKey} />
            </FormRow>
            {plan.sized && (
                <FormRow
                    id="deploy-longest"
                    label="Longest request"
                    align="start"
                    tip="Prompt and answer, up to the model's context. A longer request is refused."
                >
                    <NumberField
                        id="deploy-longest"
                        min={LEAST_TOKENS}
                        max={sizing.context_tokens}
                        step={TOKEN_STEP}
                        unit="tokens"
                        value={choice.longest}
                        placeholder={tokens(plan.longest)}
                        onValueChange={(next) => onChange({ ...choice, longest: next })}
                    />
                    <span className="text-sm text-muted-foreground">
                        {`Max ${tokens(sizing.context_tokens)}`}
                    </span>
                </FormRow>
            )}
            {plan.sized && plan.gpuClass === "fixed" && (
                <FormRow
                    id="deploy-memory"
                    label="Memory"
                    align="start"
                    tip="The weights, the engine's own memory and one request of the longest size."
                >
                    <NumberField
                        id="deploy-memory"
                        min={0.5}
                        step={0.5}
                        unit="GB"
                        value={choice.memoryGb}
                        placeholder={(plan.least / GIB).toFixed(1)}
                        onValueChange={(next) => onChange({ ...choice, memoryGb: next })}
                    />
                    <span className="text-sm text-muted-foreground">
                        {`At least ${gb(plan.least)}`}
                    </span>
                </FormRow>
            )}
            {plan.sized && (
                <FormRow align="start">
                    {plan.blocked ? (
                        <span
                            className="flex flex-col items-start gap-1 text-sm text-destructive"
                            role="alert"
                        >
                            <span>
                                {plan.blocked}
                                {plan.fits !== null && plan.fits >= LEAST_TOKENS && (
                                    <>
                                        {" Requests of up to "}
                                        {tokens(plan.fits)}
                                        {" tokens fit in "}
                                        <PoolLink name={target} newTab />.
                                    </>
                                )}
                            </span>
                            {plan.fits !== null && plan.fits >= LEAST_TOKENS && (
                                <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => onChange({ ...choice, longest: plan.fits })}
                                >
                                    {`Use ${tokens(plan.fits)} tokens`}
                                </Button>
                            )}
                        </span>
                    ) : (
                        <span className="flex flex-col gap-0.5 text-sm" data-testid="gpu-holds">
                            <Tip
                                tip={
                                    typical &&
                                    `Measured on ${typical.source}: half the requests are under ${tokens(typical.median_tokens)} tokens, 95% under ${tokens(typical.high_tokens)}.`
                                }
                            >
                                <span className="tabular-nums">{holdsText(sizing, plan)}</span>
                            </Tip>
                        </span>
                    )}
                </FormRow>
            )}
            {!plan.sized && plan.blocked && (
                <FormRow align="start">
                    <span className="text-sm text-destructive" role="alert">
                        {plan.blocked}
                    </span>
                </FormRow>
            )}
        </>
    );
}

export function gpuClassText(row: {
    key: string;
    deployment: {
        gpu_class?: GpuClass | null;
        engine?: { gpu_class: GpuClass; set_by: string; set_by_key: string } | null;
    };
}): string {
    const own = row.deployment.gpu_class;
    const engine = row.deployment.engine;
    if (!own) {
        return "–";
    }
    if (engine && engine.set_by_key !== row.key && engine.gpu_class !== own) {
        return `${CLASS_LABELS[engine.gpu_class]}, set by ${engine.set_by}, which shares its engine`;
    }
    return CLASS_LABELS[own];
}
