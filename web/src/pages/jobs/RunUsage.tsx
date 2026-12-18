import { IconAlertTriangle, IconCpu, IconDeviceDesktopAnalytics } from "@tabler/icons-react";
import { Link, cn } from "obp-ui";
import type { ReactNode } from "react";
import type { JobDetail, JobUsage } from "~/api/client";
import type { Fact } from "~/components/Facts";
import { Facts } from "~/components/Facts";
import { PoolLink } from "~/components/PoolLink";
import { PanelColumns, PanelSection } from "~/components/Section";
import { ChartLegend, type ChartSeries, TimeChart } from "~/components/charts/TimeChart";
import { axisBytes, byteUnit } from "~/components/charts/axis";
import { useCan } from "~/lib/access";
import { money } from "~/lib/cost";
import { deviceHoursText, durationText } from "~/lib/jobs";
import { SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { bytes } from "~/lib/time";
import { COMPUTE } from "~/pages/settings/settingsIndex";

const SAMPLE_MS = 10_000;
const GIB = 1024 ** 3;
const PRICES_HREF = settingsHref(SETTINGS_PATHS.compute, COMPUTE.prices.anchor);
const MEMORY_SERIES: ChartSeries[] = [
    { key: "used", label: "In use", color: "var(--chart-series-2)" },
    { key: "planned", label: "Planned peak", color: "var(--muted-foreground)" },
];
const CLOCK = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
const DAY_CLOCK = new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
});
const ELAPSED_TIP =
    "Time the run held its GPU, every attempt counted; time spent paused is left out.";
const LEFT_TIP =
    "From the step rate the trainer reports: the time per step so far, times the steps left.";

type Phase = "running" | "paused" | "finished";

function phaseOf(job: Pick<JobDetail, "status">): Phase {
    if (job.status === "running") {
        return "running";
    }
    return job.status === "paused" || job.status === "queued" ? "paused" : "finished";
}

export function gpusText(gpus: number[]): string | null {
    if (gpus.length === 0) {
        return null;
    }
    return gpus.length === 1 ? `GPU ${gpus[0]}` : `GPUs ${gpus.join(", ")}`;
}

export function finishText(value: string, now: number = Date.now()): string {
    const at = new Date(value);
    const sameDay = at.toDateString() === new Date(now).toDateString();
    return (sameDay ? CLOCK : DAY_CLOCK).format(at);
}

function gigabytes(value: number): string {
    return `${(value / GIB).toFixed(1)} GB`;
}

function hoursText(hours: number, kind: JobUsage["kind"]): string {
    return `${deviceHoursText({ hours })} ${kind === "cpu" ? "CPU-hours" : "GPU-hours"}`;
}

function Figure({ children }: { children: ReactNode }) {
    return <span className="tabular-nums">{children}</span>;
}

function RunPlace({ usage }: { usage: JobUsage }) {
    const gpus = gpusText(usage.gpus);
    if (!usage.pool) {
        return <span className="text-muted-foreground">–</span>;
    }
    return (
        <span className="inline-flex min-w-0 items-baseline gap-1.5">
            <PoolLink name={usage.pool} machine={usage.host} className="min-w-0" />
            {gpus && <span className="shrink-0 text-muted-foreground">{`· ${gpus}`}</span>}
        </span>
    );
}

export function spentText(usage: JobUsage, running: boolean): string {
    const so = running ? " so far" : "";
    if (usage.cost !== null && usage.currency) {
        return `${money(usage.cost, usage.currency)}${so}`;
    }
    return `${hoursText(usage.device_hours, usage.kind)}${so}`;
}

export function totalText(usage: JobUsage): string | null {
    if (usage.estimated_cost !== null && usage.currency) {
        return `about ${money(usage.estimated_cost, usage.currency)} in all`;
    }
    if (usage.estimated_device_hours !== null) {
        return `about ${hoursText(usage.estimated_device_hours, usage.kind)} in all`;
    }
    return null;
}

function NoPrice({ usage }: { usage: JobUsage }) {
    const can = useCan();
    return (
        <span className="text-muted-foreground">
            {"No price for pool "}
            {usage.pool ? <PoolLink name={usage.pool} /> : "–"}
            {". "}
            {can.admin && (
                <Link href={PRICES_HREF} className="text-primary hover:underline">
                    Set one
                </Link>
            )}
        </span>
    );
}

function costValue(usage: JobUsage, running: boolean): ReactNode {
    if (usage.cost === null || !usage.currency) {
        return <NoPrice usage={usage} />;
    }
    const total = running ? totalText(usage) : null;
    const price = usage.hourly_price
        ? `at ${money(usage.hourly_price, usage.currency)} per GPU-hour`
        : "";
    return (
        <span>
            <Figure>{`${money(usage.cost, usage.currency)}${running ? " so far" : ""}`}</Figure>
            {total && <Figure>{` · ${total}`}</Figure>}
            <span className="block text-sm text-muted-foreground tabular-nums">{price}</span>
        </span>
    );
}

function hoursValue(usage: JobUsage, running: boolean): ReactNode {
    const estimated = usage.estimated_device_hours;
    const total =
        running && estimated !== null
            ? ` · about ${deviceHoursText({ hours: estimated })} in all`
            : "";
    const so = running ? " so far" : "";
    return (
        <span>
            <Figure>{`${deviceHoursText({ hours: usage.device_hours })}${so}${total}`}</Figure>
            {usage.devices > 1 && (
                <span className="text-muted-foreground tabular-nums">{` · ${usage.devices} GPUs`}</span>
            )}
        </span>
    );
}

function usageFacts(usage: JobUsage, job: Pick<JobDetail, "status">): Fact[] {
    const phase = phaseOf(job);
    const running = phase === "running";
    const facts: Fact[] = [
        [running ? "Runs on" : "Ran on", <RunPlace key="place" usage={usage} />],
        [
            phase === "finished" ? "Total time" : "Elapsed",
            <Figure key="elapsed">{durationText(usage.elapsed_seconds)}</Figure>,
            ELAPSED_TIP,
        ],
    ];
    if (running) {
        facts.push(
            [
                "Time left",
                <Figure key="left">
                    {usage.eta_seconds === null ? "–" : durationText(usage.eta_seconds)}
                </Figure>,
                LEFT_TIP,
            ],
            [
                "Finishes",
                <Figure key="finishes">
                    {usage.finishes_at ? finishText(usage.finishes_at) : "–"}
                </Figure>,
            ],
        );
    }
    facts.push(
        [usage.kind === "cpu" ? "CPU-hours" : "GPU-hours", hoursValue(usage, running)],
        ["Cost", costValue(usage, running)],
    );
    return facts;
}

type MemoryHeadline = { used: number; planned: number | null; over: boolean };

function Headline({ value, note }: { value: MemoryHeadline; note: string }) {
    const planned = value.planned === null ? "" : ` of ${gigabytes(value.planned)} planned`;
    return (
        <div className="flex flex-col gap-0.5">
            <p
                className={cn(
                    "flex items-center gap-2 text-base font-semibold tabular-nums",
                    value.over && "text-warning",
                )}
            >
                {value.over && <IconAlertTriangle aria-hidden="true" className="size-4 shrink-0" />}
                {`${gigabytes(value.used)}${planned}`}
            </p>
            <p className="text-sm text-muted-foreground">
                {value.over ? "Above the planner's estimate. " : ""}
                {note}
            </p>
        </div>
    );
}

function measuredNote(usage: JobUsage): string {
    const where = [gpusText(usage.gpus), usage.host ? `on ${usage.host}` : null]
        .filter(Boolean)
        .join(" ");
    const others = usage.memory?.others_bytes ?? 0;
    const beside = others > 0 ? `; ${bytes(others)} live models hold there is left out` : "";
    const fullest = usage.gpus.length > 1 ? "the fullest of " : "";
    const each = usage.gpus.length > 1 ? ", against the plan for each GPU" : "";
    return `Measured by the machine on ${fullest}${where}${beside}${each}.`;
}

function memoryRows(usage: JobUsage) {
    const planned = usage.planned_bytes ?? null;
    return (usage.memory?.history ?? []).map((point) => ({
        at: Date.parse(point.at),
        used: point.used_bytes,
        planned,
    }));
}

export function LiveMemory({ usage, height }: { usage: JobUsage; height?: number }) {
    const memory = usage.memory;
    if (!memory) {
        return null;
    }
    const rows = memoryRows(usage);
    const series = usage.planned_bytes ? MEMORY_SERIES : MEMORY_SERIES.slice(0, 1);
    const used = memory.used_bytes;
    return (
        <div className="flex min-w-0 flex-col gap-3">
            {used === null ? (
                <p className="text-muted-foreground">
                    {`Waiting for the machine's first measure${usage.planned_bytes ? `; ${bytes(usage.planned_bytes)} planned` : ""}.`}
                </p>
            ) : (
                <Headline
                    value={{ used, planned: usage.planned_bytes ?? null, over: memory.over }}
                    note={measuredNote(usage)}
                />
            )}
            {rows.length > 1 && (
                <>
                    <ChartLegend series={series} />
                    <TimeChart
                        kind="lines"
                        rows={rows}
                        series={series}
                        format={gigabytes}
                        axisFormat={axisBytes}
                        axisUnit={byteUnit}
                        bucketMs={SAMPLE_MS}
                        label="GPU memory of the run against the planned peak, last hour"
                        height={height}
                    />
                </>
            )}
        </div>
    );
}

function FinishedMemory({ usage, peak }: { usage: JobUsage; peak: number | null | undefined }) {
    if (peak === null || peak === undefined) {
        return (
            <p className="text-muted-foreground">
                {usage.planned_bytes
                    ? `${bytes(usage.planned_bytes)} planned. The run reported no measure.`
                    : "The run reported no measure."}
            </p>
        );
    }
    const planned = usage.planned_bytes ?? null;
    return (
        <Headline
            value={{ used: peak, planned, over: planned !== null && peak > planned }}
            note="The trainer's own peak. The machine's chart shows while a run trains."
        />
    );
}

function MemoryBody({
    usage,
    job,
    peak,
}: { usage: JobUsage; job: JobDetail; peak: number | null | undefined }) {
    const phase = phaseOf(job);
    if (phase === "running" && usage.memory) {
        return <LiveMemory usage={usage} />;
    }
    if (phase === "running") {
        return (
            <p className="text-muted-foreground">
                {`The machine measures memory per GPU on NVIDIA, AMD and Intel GPUs; this run trains on ${job.device ?? "a device it does not report"}.`}
            </p>
        );
    }
    if (phase === "paused") {
        return (
            <p className="text-muted-foreground">
                {job.status === "paused"
                    ? "A paused run holds no GPU."
                    : "Waiting for its next attempt; it holds no GPU until then."}
            </p>
        );
    }
    return <FinishedMemory usage={usage} peak={peak} />;
}

export function UsageSections({
    job,
    usage,
    peak,
}: { job: JobDetail; usage: JobUsage; peak: number | null | undefined }) {
    return (
        <PanelColumns stretch>
            <PanelSection
                icon={IconCpu}
                title="Compute"
                description="Where it runs, how long and what it costs."
                tip="Cost is GPU-hours times the pool's price per hour from Settings › Compute › Compute prices. Time left and the totals come from the step rate."
            >
                <Facts items={usageFacts(usage, job)} />
            </PanelSection>
            <PanelSection
                icon={IconDeviceDesktopAnalytics}
                title="GPU memory"
                description="What the run uses against the training planner's estimate."
                tip="Measured by the machine about every 15 s on the GPUs the run holds. On a GPU shared with a live model, the memory the model holds is left out."
            >
                <MemoryBody usage={usage} job={job} peak={peak} />
            </PanelSection>
        </PanelColumns>
    );
}
