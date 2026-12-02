import {
    IconCircleX,
    IconHourglass,
    IconPlayerPause,
    IconPlayerPlay,
    IconRotate,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    cn,
    useToast,
} from "obp-ui";
import type { ReactNode } from "react";
import {
    type JobDetail,
    type JobInfo,
    type JobMetrics,
    type JobUsage,
    type JobWait,
    type VersionInfo,
    api,
    unwrap,
} from "~/api/client";
import { useDatasetVersions } from "~/api/dataQueries";
import { keys } from "~/api/queries";
import { Facts } from "~/components/Facts";
import { canCancel, canPause, canResume } from "~/components/JobSelection";
import { WaitLineText } from "~/components/JobWait";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, PanelSection } from "~/components/Section";
import { ProgressBar } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { money } from "~/lib/cost";
import { count, percent } from "~/lib/format";
import { deviceHoursText, durationText, jobDuration } from "~/lib/jobs";
import { jobHref, jobLogsHref, trainingMethodOf } from "~/lib/modelLinks";
import { methodLabel } from "~/lib/trainingMethods";
import { LiveMemory, finishText, gpusText, spentText, totalText } from "../../jobs/RunUsage";
import { LossBody, stepText } from "../../jobs/TrainingPanel";
import {
    type RunValues,
    type SettingChange,
    cappedRows,
    labelOf,
    presetChanges,
    recordedRun,
} from "./train/recipe";
import type { Peers, Phase } from "./versionState";
import { failureReason, finishedBeforeCancel, retry } from "./versions";

const CHART_BOX = "h-[26rem]";
const LOSS_LANE = 184;
const SIDE_CHART = 150;

const SETTINGS: Record<string, [string, (value: unknown) => string]> = {
    epochs: ["Epochs", String],
    learning_rate: ["Learning rate", String],
    rank: ["Rank", String],
    max_rows: ["Row limit", (value) => count(Number(value))],
    seq_len: ["Sequence length", (value) => count(Number(value))],
    strategy: ["Adapter", (value) => STRATEGIES[String(value)] ?? String(value)],
    alpha: ["Alpha", String],
    warmup: ["Warmup", (value) => percent(Number(value))],
    scheduler: ["Schedule", String],
    dropout: ["Dropout", String],
    weight_decay: ["Weight decay", String],
    micro_batch: ["Batch", String],
    grad_accum: ["Accumulation", String],
    seed: ["Seed", String],
};

const STRATEGIES: Record<string, string> = { lora: "LoRA", qlora: "QLoRA", full: "None" };

const INLINE_CHANGES = 2;
const NO_LIMIT = "none";

type Change = { name: string; before: string; after: string };

export type Available = (version: VersionInfo) => number | null;

function recipeOf(version: VersionInfo): Record<string, unknown> {
    return version.recipe as Record<string, unknown>;
}

function numberOf(value: unknown): number | null {
    const found = Number(value);
    return value === null || value === undefined || !Number.isFinite(found) ? null : found;
}

function shownSetting(version: VersionInfo, key: string, available: Available): unknown {
    const value = recipeOf(version)[key];
    if (key !== "max_rows" || value === undefined || value === null) {
        return value;
    }
    const rows = available(version);
    return rows !== null && cappedRows(numberOf(value), rows) === null ? NO_LIMIT : value;
}

function settingChanges(version: VersionInfo, other: VersionInfo, available: Available): Change[] {
    return Object.entries(SETTINGS).flatMap(([key, [name, format]]) => {
        const before = shownSetting(other, key, available);
        const after = shownSetting(version, key, available);
        if (after === undefined || after === null || before === undefined || before === null) {
            return [];
        }
        const text = (value: unknown) => (value === NO_LIMIT ? NO_LIMIT : format(value));
        return String(before) === String(after)
            ? []
            : [{ name, before: text(before), after: text(after) }];
    });
}

function rowsText(rows: number): string {
    return `${count(rows)} ${rows === 1 ? "row" : "rows"}`;
}

function dataText(version: VersionInfo, named: boolean): string {
    const number = `v${version.dataset_version_number ?? "–"}`;
    const label = named && version.dataset_slug ? `${version.dataset_slug} ${number}` : number;
    const feedback = version.dataset_version_feedback_rows ?? 0;
    return feedback > 0 ? `${label} + ${rowsText(feedback)} from feedback` : label;
}

function dataChange(version: VersionInfo, other: VersionInfo): Change | null {
    if (version.dataset_version_id === other.dataset_version_id) {
        return null;
    }
    const named = version.dataset_slug !== other.dataset_slug;
    const before = dataText(other, named);
    const after = dataText(version, named);
    return before === after
        ? {
              name: "Data",
              before: `${before}, ${rowsText(other.dataset_version_rows ?? 0)}`,
              after: `${after}, ${rowsText(version.dataset_version_rows ?? 0)}`,
          }
        : { name: "Data", before, after };
}

export function previousTrained(
    versions: VersionInfo[],
    version: VersionInfo,
): VersionInfo | undefined {
    return versions
        .filter(
            (item) =>
                item.kind !== "prompt" && item.number < version.number && item.status === "ready",
        )
        .sort((left, right) => right.number - left.number)[0];
}

function lowerFirst(text: string): string {
    return text.charAt(0).toLowerCase() + text.slice(1);
}

function settingText(version: VersionInfo, key: string): string {
    const found = SETTINGS[key];
    return found ? `${lowerFirst(found[0])} ${found[1](recipeOf(version)[key])}` : key;
}

function changeText(version: VersionInfo, change: SettingChange): string {
    const found = SETTINGS[change.key];
    if (!found || change.before === null || change.after === null) {
        return settingText(version, change.key);
    }
    return `${lowerFirst(found[0])} ${found[1](change.before)} → ${found[1](change.after)}`;
}

function runValues(version: VersionInfo, available: Available): RunValues {
    const recipe = recipeOf(version);
    const overrides = Array.isArray(recipe.overrides) ? (recipe.overrides as string[]) : [];
    return {
        rank: numberOf(recipe.rank),
        epochs: numberOf(recipe.epochs),
        learningRate: numberOf(recipe.learning_rate),
        maxRows: numberOf(recipe.max_rows),
        available: available(version),
        overrides,
        method: trainingMethodOf(version.method) ?? "sft",
    };
}

export function presetText(version: VersionInfo, available: Available): string {
    const run = runValues(version, available);
    if (!recordedRun(run)) {
        return "Default settings";
    }
    const { basis, changes } = presetChanges(run);
    const label = labelOf(basis);
    return changes.length === 0
        ? `${label} preset`
        : `Changed from ${label}: ${changes.map((change) => changeText(version, change)).join(", ")}`;
}

function recorded(version: VersionInfo): boolean {
    const recipe = recipeOf(version);
    return Object.keys(SETTINGS).some((key) => recipe[key] !== undefined && recipe[key] !== null);
}

function methodChange(version: VersionInfo, other: VersionInfo): Change | null {
    const before = methodLabel(other.method);
    const after = methodLabel(version.method);
    return before === after ? null : { name: "Method", before, after };
}

function changesFrom(version: VersionInfo, other: VersionInfo, available: Available): Change[] {
    const method = methodChange(version, other);
    const settings = settingChanges(version, other, available).filter(
        (change) => !method || change.name !== SETTINGS.strategy[0],
    );
    return [method, dataChange(version, other), ...settings].filter(
        (change): change is Change => change !== null,
    );
}

function ChangeItem({ change }: { change: Change }) {
    return (
        <span className="whitespace-nowrap">
            {change.name}{" "}
            <span className="text-foreground tabular-nums">
                {change.before} → {change.after}
            </span>
        </span>
    );
}

function ChangeTable({
    changes,
    before,
    after,
}: { changes: Change[]; before: string; after: string }) {
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Setting</TableHead>
                    <TableHead>{before}</TableHead>
                    <TableHead>{after}</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {changes.map((change) => (
                    <TableRow key={change.name}>
                        <TableCell className="text-muted-foreground">{change.name}</TableCell>
                        <TableCell className="tabular-nums">{change.before}</TableCell>
                        <TableCell className="font-semibold tabular-nums">{change.after}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

function MoreChanges({
    changes,
    hidden,
    before,
    after,
}: { changes: Change[]; hidden: number; before: string; after: string }) {
    return (
        <Popover>
            <PopoverTrigger asChild>
                <button type="button" className="text-primary hover:underline">
                    {`+${hidden} more`}
                </button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-auto min-w-80 max-w-xl p-0">
                <div className="border-b px-3 py-2 text-sm text-muted-foreground">
                    {`${changes.length} changes from ${before}`}
                </div>
                <ChangeTable changes={changes} before={before} after={after} />
            </PopoverContent>
        </Popover>
    );
}

function ChangesNote({
    version,
    other,
    label,
    available,
}: {
    version: VersionInfo;
    other: VersionInfo | undefined;
    label: string;
    available: Available;
}) {
    if (!other || !recorded(other)) {
        return null;
    }
    const changes = changesFrom(version, other, available);
    if (changes.length === 0) {
        return <Note>{`Same settings and data as ${label}`}</Note>;
    }
    const inline =
        changes.length <= INLINE_CHANGES + 1 ? changes : changes.slice(0, INLINE_CHANGES);
    const hidden = changes.length - inline.length;
    return (
        <Note>
            {`Changed from ${label}: `}
            {inline.map((change, index) => (
                <span key={change.name}>
                    {index > 0 && " · "}
                    <ChangeItem change={change} />
                </span>
            ))}
            {hidden > 0 && (
                <>
                    {" · "}
                    <MoreChanges
                        changes={changes}
                        hidden={hidden}
                        before={`v${other.number}`}
                        after={`v${version.number}`}
                    />
                </>
            )}
        </Note>
    );
}

function RetryRun({ slug, version }: { slug: string; version: VersionInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const toast = useToast();
    const again = useMutation({
        mutationFn: () => retry(slug, version.number),
        onSuccess: () => client.invalidateQueries(),
        onError: async (error) => {
            toast({ title: "Retry failed", description: error.message, tone: "destructive" });
            await client.invalidateQueries();
        },
    });
    if (!can.build || version.status !== "failed") {
        return null;
    }
    return (
        <Button variant="outline" loading={again.isPending} onClick={() => again.mutate()}>
            <IconRotate aria-hidden="true" />
            Retry
        </Button>
    );
}

const RUN_TIPS: Record<string, string> = {
    sft: "Supervised fine-tuning of a LoRA adapter: training and held-out loss per step.",
    full: "Full fine-tuning of every weight: training and held-out loss per step.",
    dpo: "Preference tuning (DPO) on pairs from accepted feedback: the preference loss per step.",
    grpo: "Reinforcement fine-tuning (GRPO) with the graders as rewards: the policy loss per step.",
};

function runTip(version: VersionInfo): string {
    return RUN_TIPS[version.method ?? "sft"] ?? RUN_TIPS.sft;
}

function markCancelling(versions: VersionInfo[] | undefined, jobId: number) {
    return versions?.map((item) =>
        item.job?.id === jobId ? { ...item, job: { ...item.job, cancel_requested: true } } : item,
    );
}

function jobAction(job: JobInfo, action: "pause" | "resume") {
    const target = { params: { path: { job_id: job.id } } };
    return action === "pause"
        ? unwrap(api.POST("/api/jobs/{job_id}/pause", target))
        : unwrap(api.POST("/api/jobs/{job_id}/resume", target));
}

function PauseRun({ job }: { job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const pause = useMutation({
        mutationFn: () => jobAction(job, "pause"),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canPause(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={pause.error} />
            <Button variant="outline" loading={pause.isPending} onClick={() => pause.mutate()}>
                <IconPlayerPause aria-hidden="true" />
                Pause
            </Button>
        </>
    );
}

function ResumeRun({ job }: { job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const resume = useMutation({
        mutationFn: () => jobAction(job, "resume"),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canResume(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={resume.error} />
            <Button loading={resume.isPending} onClick={() => resume.mutate()}>
                <IconPlayerPlay aria-hidden="true" />
                Resume
            </Button>
        </>
    );
}

function CancelRun({ slug, job }: { slug: string; job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const cancel = useMutation({
        mutationFn: () =>
            unwrap(api.POST("/api/jobs/{job_id}/cancel", { params: { path: { job_id: job.id } } })),
        onMutate: () =>
            client.setQueryData<VersionInfo[]>(keys.versions(slug), (old) =>
                markCancelling(old, job.id),
            ),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canCancel(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={cancel.error} />
            <Button
                variant="destructive-outline"
                loading={cancel.isPending}
                onClick={() => cancel.mutate()}
            >
                <IconCircleX aria-hidden="true" />
                Cancel
            </Button>
        </>
    );
}

export type RanOn = {
    pool: string | null;
    machine: string | null;
    moved?: string | null;
    gpus?: string | null;
};

export function ranOn(
    version: VersionInfo,
    job: JobDetail | undefined,
    usage?: JobUsage,
): RanOn | null {
    const parts = [job?.host, job?.device].filter(Boolean);
    if (parts.length > 0) {
        return {
            pool: job?.pool ?? null,
            machine: parts.join(" · "),
            moved: job?.fallback ?? null,
            gpus: usage ? gpusText(usage.gpus) : null,
        };
    }
    const plan = (version.recipe as { plan?: { machine?: unknown; pool?: unknown } }).plan;
    const machine = typeof plan?.machine === "string" ? plan.machine : null;
    const pool = typeof plan?.pool === "string" && plan.pool ? plan.pool : null;
    return machine || pool ? { pool, machine } : null;
}

function PlaceText({ place }: { place: RanOn }) {
    if (!place.pool) {
        return <span className="font-mono text-sm">{place.machine}</span>;
    }
    return (
        <span className="inline-flex min-w-0 items-baseline gap-1.5">
            <PoolLink name={place.pool} machine={place.machine} className="max-w-72" />
            {place.gpus && (
                <span className="shrink-0 font-normal text-muted-foreground">{`· ${place.gpus}`}</span>
            )}
        </span>
    );
}

function RanOnText({ place }: { place: RanOn | null }) {
    if (!place) {
        return <span className="text-muted-foreground">–</span>;
    }
    if (!place.moved) {
        return <PlaceText place={place} />;
    }
    const reason = `Moved to the CPU, so it ran slower: ${place.moved.replace(/\.+$/, "")}.`;
    return (
        <span className="flex flex-col">
            <PlaceText place={place} />
            <span className="text-sm font-normal text-warning" title={reason}>
                Moved from the Metal GPU
            </span>
        </span>
    );
}

export function useAvailableRows(version: VersionInfo): Available {
    const data = useDatasetVersions(version.dataset_slug ?? "", version.kind !== "prompt");
    return (item) => {
        const found = data.data?.find((entry) => entry.id === item.dataset_version_id);
        return found ? (found.counts.train ?? 0) + (found.feedback_rows ?? 0) : null;
    };
}

function useTrainedRows(version: VersionInfo): number | null {
    const recipe = recipeOf(version);
    const measured = Number(recipe.examples);
    const data = useDatasetVersions(
        version.dataset_slug ?? "",
        version.kind !== "prompt" && !(measured > 0),
    );
    if (measured > 0) {
        return measured;
    }
    const found = data.data?.find((item) => item.id === version.dataset_version_id);
    const rows = found?.counts.train;
    if (rows === undefined) {
        return null;
    }
    const cap = Number(recipe.max_rows);
    return cap > 0 ? Math.min(rows, cap) : rows;
}

function Progress({ version, label }: { version: VersionInfo; label: string }) {
    const value = version.job?.progress ?? 0;
    return (
        <div className="shrink-0">
            <div className="text-sm text-muted-foreground">{label}</div>
            <div className="flex h-6 items-center gap-2">
                <ProgressBar
                    value={value}
                    label={`v${version.number} ${label.toLowerCase()}`}
                    className="w-28"
                />
                <span className="text-base font-semibold tabular-nums">{`${Math.round(value * 100)}%`}</span>
            </div>
        </div>
    );
}

function Stats({ children }: { children: ReactNode }) {
    return <div className="flex min-h-11 min-w-0 flex-nowrap items-start gap-x-8">{children}</div>;
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
    return (
        <div className="flex min-w-0 shrink-0 flex-col last:shrink">
            <div className="truncate text-sm text-muted-foreground">{label}</div>
            <div className="flex min-w-0 truncate text-base font-semibold tabular-nums">
                {value}
            </div>
        </div>
    );
}

const NOTE_TONES = {
    muted: "text-muted-foreground",
    warning: "text-warning",
    destructive: "text-destructive",
};

function Note({
    children,
    tone = "muted",
}: { children: ReactNode; tone?: keyof typeof NOTE_TONES }) {
    return <p className={cn("min-h-5 truncate text-sm", NOTE_TONES[tone])}>{children}</p>;
}

function WaitNote({ wait, run }: { wait: JobWait; run: JobInfo }) {
    return (
        <Note>
            <WaitLineText line={wait.line} />
            {" · "}
            <Link href={jobHref(run)} className="text-primary tabular-nums hover:underline">
                {`Job #${run.id}`}
            </Link>
        </Note>
    );
}

function ChartBox({ children }: { children: ReactNode }) {
    return <div className={cn("flex flex-col overflow-hidden", CHART_BOX)}>{children}</div>;
}

function Empty({ children }: { children: ReactNode }) {
    return (
        <div
            className={cn(
                "flex items-center justify-center rounded-md border px-3 text-center text-muted-foreground",
                CHART_BOX,
            )}
        >
            {children}
        </div>
    );
}

function Chart({
    detail,
    metrics,
}: { detail: JobDetail | undefined; metrics: JobMetrics | undefined }) {
    if (!detail) {
        return <Empty>No training run to chart.</Empty>;
    }
    if (!metrics?.training?.points.length) {
        return (
            <Empty>
                {detail.status === "queued" || detail.status === "running"
                    ? "The loss chart starts with the first training step."
                    : "This run recorded no training steps."}
            </Empty>
        );
    }
    return (
        <ChartBox>
            <LossBody job={detail} metrics={metrics} lossHeight={LOSS_LANE} />
        </ChartBox>
    );
}

function checkpointPlace(run: JobInfo | undefined): RanOn | null {
    return run?.checkpoint_host
        ? { pool: run.checkpoint_pool ?? null, machine: run.checkpoint_host }
        : null;
}

function WaitingText({ run }: { run: JobInfo | undefined }) {
    const place = checkpointPlace(run);
    if (place) {
        return (
            <span className="flex min-w-0 items-center gap-1 font-normal">
                Waiting for
                <PlaceText place={place} />
            </span>
        );
    }
    return <>{run && run.attempt > 0 ? "Retrying" : "Queued"}</>;
}

function Resumed({ detail }: { detail: JobDetail | undefined }) {
    const step = detail?.resumed_from;
    if (step === null || step === undefined) {
        return null;
    }
    return <Stat label="Checkpoint" value={`Resumed from step ${count(step)}`} />;
}

function phaseStats(
    phase: Phase,
    version: VersionInfo,
    run: JobInfo | undefined,
    training: JobMetrics["training"],
    place: RanOn | null,
    rows: number | null,
    detail: JobDetail | undefined,
    usage: JobUsage | undefined,
): ReactNode {
    if (phase === "queued") {
        return (
            <>
                <Progress version={version} label="Training" />
                <Stat label="Status" value={<WaitingText run={run} />} />
            </>
        );
    }
    if (phase === "paused") {
        return (
            <>
                <Progress version={version} label="Paused at" />
                <Stat label="Reached step" value={training ? stepText(training) : "–"} />
                <Stat
                    label="Checkpoint on"
                    value={<RanOnText place={checkpointPlace(run) ?? place} />}
                />
            </>
        );
    }
    if (phase === "training") {
        const eta = usage ? usage.eta_seconds : training?.eta_seconds;
        const elapsed = usage ? durationText(usage.elapsed_seconds) : run ? jobDuration(run) : "–";
        return (
            <>
                <Progress version={version} label="Training" />
                <Stat label="Step" value={training ? stepText(training) : "–"} />
                <Stat label="Elapsed" value={elapsed} />
                <Stat label="Time left" value={typeof eta === "number" ? durationText(eta) : "–"} />
                <Resumed detail={detail} />
                <Stat label="Runs on" value={<RanOnText place={place} />} />
            </>
        );
    }
    if (phase === "failed" || phase === "cancelled") {
        const stopped =
            phase === "failed"
                ? "Failed after"
                : finishedBeforeCancel(version)
                  ? "Finished in"
                  : "Cancelled after";
        return (
            <>
                <Stat label={stopped} value={run ? jobDuration(run) : "–"} />
                <Stat label="Reached step" value={training ? stepText(training) : "–"} />
                <Resumed detail={detail} />
                <Stat label="Ran on" value={<RanOnText place={place} />} />
            </>
        );
    }
    return (
        <>
            <Stat label="Rows trained" value={rows === null ? "–" : count(rows)} />
            <Stat label="Steps" value={training ? stepText(training) : "–"} />
            {usage && <FinishedStats usage={usage} />}
            <Resumed detail={detail} />
            <Stat label="Ran on" value={<RanOnText place={place} />} />
        </>
    );
}

function FinishedStats({ usage }: { usage: JobUsage }) {
    return (
        <>
            <Stat label="Took" value={durationText(usage.elapsed_seconds)} />
            <Stat
                label={usage.kind === "cpu" ? "CPU-hours" : "GPU-hours"}
                value={deviceHoursText({ hours: usage.device_hours })}
            />
            {usage.cost !== null && usage.currency && (
                <Stat label="Cost" value={money(usage.cost, usage.currency)} />
            )}
        </>
    );
}

function RunSide({ usage, device }: { usage: JobUsage; device: string | null | undefined }) {
    const total = totalText(usage);
    const finishes = usage.finishes_at ? finishText(usage.finishes_at) : "–";
    return (
        <aside className="flex min-w-0 flex-col gap-4 xl:border-l xl:pl-panel">
            <div className="flex min-w-0 flex-col gap-2">
                <h3 className="font-medium">GPU memory</h3>
                {usage.memory ? (
                    <LiveMemory usage={usage} height={SIDE_CHART} />
                ) : (
                    <p className="text-sm text-muted-foreground">
                        {`Measured per GPU on NVIDIA, AMD and Intel GPUs; this run trains on ${device ?? "a device it does not report"}.`}
                    </p>
                )}
            </div>
            <Facts
                items={[
                    [
                        "Finishes",
                        <span key="finishes" className="tabular-nums">
                            {finishes}
                        </span>,
                    ],
                    [
                        usage.cost !== null
                            ? "Cost"
                            : usage.kind === "cpu"
                              ? "CPU-hours"
                              : "GPU-hours",
                        <span key="spent" className="tabular-nums">
                            {spentText(usage, true)}
                            {total && <span className="block text-muted-foreground">{total}</span>}
                        </span>,
                    ],
                ]}
            />
        </aside>
    );
}

export function TrainingSection({
    slug,
    versions,
    version,
    phase,
    peers,
    run,
    detail,
    wait,
    metrics,
    usage,
    metricsError,
    onRetry,
}: {
    slug: string;
    versions: VersionInfo[];
    version: VersionInfo;
    phase: Phase;
    peers: Peers;
    run: JobInfo | undefined;
    detail: JobDetail | undefined;
    wait: JobWait | null | undefined;
    metrics: JobMetrics | undefined;
    usage: JobUsage | undefined;
    metricsError: unknown;
    onRetry: () => unknown;
}) {
    const rows = useTrainedRows(version);
    const available = useAvailableRows(version);
    const active = version.job && canCancel(version.job) ? version.job : undefined;
    const trainJob = version.job?.kind === "train" ? version.job : undefined;
    const startedFrom = versions.find((item) => item.number === version.from_version);
    const compareTo = startedFrom ?? peers.live ?? previousTrained(versions, version);
    const liveLabel = !startedFrom && compareTo === peers.live ? "live " : "";
    const compareLabel = compareTo ? `${liveLabel}v${compareTo.number}` : "";
    const actions = (
        <span className="flex h-8 items-center gap-2">
            {trainJob && <PauseRun job={trainJob} />}
            {trainJob && <ResumeRun job={trainJob} />}
            {active && <CancelRun slug={slug} job={active} />}
            <RetryRun slug={slug} version={version} />
        </span>
    );
    const prompt = version.kind === "prompt";
    const stopped = phase === "failed" || phase === "cancelled";
    const stats = prompt ? (
        <>
            <Stat label="Method" value="Instructions only" />
            <Stat label="Few-shot examples" value={count(version.shots)} />
        </>
    ) : (
        <>
            <Stat label="Method" value={methodLabel(version.method)} />
            {phaseStats(
                phase,
                version,
                run,
                metrics?.training,
                ranOn(version, detail, usage),
                rows,
                detail,
                usage,
            )}
        </>
    );
    const note = prompt ? (
        <Note>The base model with its instructions; no weights of its own.</Note>
    ) : stopped ? (
        <Note tone={phase === "failed" ? "destructive" : "muted"}>
            <span title={failureReason(version)}>{failureReason(version)}</span>
            {run && (
                <>
                    {" "}
                    <Link href={jobLogsHref(run)} className="text-primary hover:underline">
                        View logs
                    </Link>
                </>
            )}
        </Note>
    ) : (
        <ChangesNote
            version={version}
            other={compareTo}
            label={compareLabel}
            available={available}
        />
    );
    return (
        <PanelSection icon={IconHourglass} title="Training" tip={runTip(version)} actions={actions}>
            <div className="flex flex-col gap-3">
                <Stats>{stats}</Stats>
                {wait && run && <WaitNote wait={wait} run={run} />}
                {note}
                <ErrorLine error={metricsError} onRetry={onRetry} />
                {prompt ? (
                    <Empty>
                        {version.number === 0
                            ? "v0 is the prompt-only baseline; it isn't trained."
                            : `v${version.number} is prompt-only; it isn't trained.`}
                    </Empty>
                ) : phase === "training" && usage ? (
                    <div className="grid gap-x-panel gap-y-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
                        <Chart detail={detail} metrics={metrics} />
                        <RunSide usage={usage} device={detail?.device} />
                    </div>
                ) : (
                    <Chart detail={detail} metrics={metrics} />
                )}
            </div>
        </PanelSection>
    );
}
