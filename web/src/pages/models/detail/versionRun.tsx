import { IconHourglass } from "@tabler/icons-react";
import { Link, cn } from "obp-ui";
import type { ReactNode } from "react";
import type { JobDetail, JobInfo, JobMetrics, JobUsage, JobWait, VersionInfo } from "~/api/client";
import { Facts } from "~/components/Facts";
import { canCancel } from "~/components/JobSelection";
import { WaitLineText } from "~/components/JobWait";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, PanelSection } from "~/components/Section";
import { ProgressBar } from "~/components/models/StatusText";
import { money } from "~/lib/cost";
import { count } from "~/lib/format";
import { deviceHoursText, durationText, jobDuration } from "~/lib/jobs";
import { jobHref, jobLogsHref } from "~/lib/modelLinks";
import { methodLabel } from "~/lib/trainingMethods";
import { LiveMemory, finishText, gpusText, spentText, totalText } from "../../jobs/RunUsage";
import { LossBody, stepText } from "../../jobs/TrainingPanel";
import { ChangesNote, Note, useAvailableRows, useTrainedRows } from "./runChanges";
import { CancelRun, PauseRun, ResumeRun, RetryRun, runTip } from "./runControls";
import type { Peers, Phase } from "./versionState";
import { failureReason, finishedBeforeCancel } from "./versionStatus";

const CHART_BOX = "h-[26rem]";
const LOSS_LANE = 184;
const SIDE_CHART = 150;

function previousTrained(versions: VersionInfo[], version: VersionInfo): VersionInfo | undefined {
    return versions
        .filter(
            (item) =>
                item.kind !== "prompt" && item.number < version.number && item.status === "ready",
        )
        .sort((left, right) => right.number - left.number)[0];
}

type RanOn = {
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
