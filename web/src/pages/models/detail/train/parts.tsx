import { IconAlertTriangle, IconHourglass, IconMemory } from "@tabler/icons-react";
import { Link, cn } from "obp-ui";
import { Fragment, type ReactNode } from "react";
import { SummaryLine } from "~/components/CreateLayout";
import { NewTabIcon, useNewTab } from "~/components/NewTab";
import { PoolLink } from "~/components/PoolLink";
import { type GaugeSegment, UsageGauge } from "~/components/UsageGauge";
import { count } from "~/lib/format";
import { servedHref, versioned } from "~/pages/infrastructure/activity";
import { type LiveModels, type OptionInfo, duration, gigabytes } from "./recipe";

export function Row({
    id,
    label,
    children,
}: { id: string; label: ReactNode; children: ReactNode }) {
    return (
        <section
            aria-labelledby={id}
            className="grid gap-label py-4 sm:grid-cols-[6rem_minmax(0,1fr)] sm:gap-x-6"
        >
            <h3 id={id} className="text-base font-medium sm:leading-8">
                {label}
            </h3>
            <div className="flex min-w-0 flex-col gap-2">{children}</div>
        </section>
    );
}

export function Meta({ children, className }: { children: ReactNode; className?: string }) {
    return (
        <p className={cn("text-sm text-muted-foreground tabular-nums", className)}>{children}</p>
    );
}

export type PresetTime = number | null | undefined | "unplanned";

export function timeText(time: PresetTime): string {
    if (time === undefined) {
        return "Estimating…";
    }
    if (time === "unplanned") {
        return "planned by the worker";
    }
    return time === null ? "Does not fit" : `≈ ${duration(time)}`;
}

const SEGMENTS = [
    { key: "weights", kind: "weights", label: "Weights" },
    { key: "adapter", kind: "adapters", label: "Adapter" },
    { key: "activations", kind: "training", label: "Activations" },
] as const;

const FULL_LABELS: Partial<Record<Segment, string>> = { adapter: "Gradients and optimiser" };

type Segment = (typeof SEGMENTS)[number]["key"];

function partsOf(option: OptionInfo): Record<Segment, number> {
    const parts = option.parts;
    const sum = (...keys: string[]) => keys.reduce((total, key) => total + (parts[key] ?? 0), 0);
    return {
        weights: sum("weights", "judge"),
        adapter: sum("adapter", "reference", "gradients", "optimizer"),
        activations: sum("activations", "logits", "generation", "overhead"),
    };
}

function segmentLabel(option: OptionInfo, key: Segment, label: string): string {
    return option.strategy === "full" ? (FULL_LABELS[key] ?? label) : label;
}

function fits(option: OptionInfo): boolean {
    return option.fits;
}

export function fitText(option: OptionInfo | null | undefined): string {
    if (!option) {
        return "does not fit";
    }
    return `fits ${gigabytes(option.peak_bytes).replace(" GB", "")} of ${gigabytes(option.available_bytes)}`;
}

export const AUTO = "auto";

export function HeldOutWarning({ heldOut }: { heldOut: number }) {
    return (
        <div
            role="alert"
            className="rounded-md border border-warning/40 bg-warning-soft px-3 py-2.5"
        >
            <p className="tabular-nums">
                <span className="font-medium text-warning">{`Only ${count(heldOut)} held-out rows. `}</span>
                {`One row moves the score by ${Math.round(100 / Math.max(heldOut, 1))} points, so versions are hard to tell apart. Add rows to the dataset so its held-out split grows.`}
            </p>
        </div>
    );
}

type LiveEngine = LiveModels["engines"][number];

type Holder = { key: string; label: string; href: string | null };

function holdersOf(engine: LiveEngine): Holder[] {
    if (engine.serves.length === 0) {
        return [{ key: engine.engine, label: engine.engine, href: null }];
    }
    return engine.serves.map((served) => ({
        key: `${engine.engine}-${served.model}`,
        label: versioned(served.name, served.version),
        href: servedHref(served),
    }));
}

function liveSegments(live: LiveModels | null): GaugeSegment[] {
    return (live?.engines ?? []).map((engine) => ({
        key: `live-${engine.engine}`,
        kind: "other",
        label: `Held by ${holdersOf(engine)
            .map((holder) => holder.label)
            .join(", ")}`,
        legend: "Live models",
        bytes: engine.held_bytes,
    }));
}

function separator(index: number, total: number): string {
    if (index === 0) {
        return "";
    }
    return index === total - 1 ? " and " : ", ";
}

function HolderNames({ holders }: { holders: Holder[] }) {
    const newTab = useNewTab();
    return holders.map((holder, index) => (
        <Fragment key={holder.key}>
            {separator(index, holders.length)}
            {holder.href ? (
                <Link
                    href={holder.href}
                    {...newTab}
                    className="text-primary underline-offset-2 hover:underline"
                >
                    {holder.label}
                    <NewTabIcon />
                </Link>
            ) : (
                holder.label
            )}
        </Fragment>
    ));
}

function LiveModelsWarning({ live }: { live: LiveModels }) {
    if (live.beside === "fits") {
        return null;
    }
    const holders = live.engines.flatMap(holdersOf);
    const many = holders.length > 1;
    const undeploy = `, or undeploy ${many ? "them" : "it"}.`;
    const waits = live.beside === "waits";
    return (
        <SummaryLine
            icon={waits ? IconHourglass : IconAlertTriangle}
            className="text-warning tabular-nums"
        >
            {waits
                ? "Waits until "
                : `Runs a slower plan in the ${gigabytes(live.room_bytes)} left beside `}
            <HolderNames holders={holders} />
            {waits ? ` ${many ? "stop" : "stops"} serving${undeploy}` : undeploy}
        </SummaryLine>
    );
}

export function MemorySummary({
    option,
    memoryLabel,
    pool,
    live,
}: {
    option: OptionInfo;
    memoryLabel: string;
    pool: string | null;
    live: LiveModels | null;
}) {
    const ok = fits(option);
    const parts = partsOf(option);
    const available = option.available_bytes ?? option.peak_bytes;
    return (
        <>
            <UsageGauge
                label={`${memoryLabel} for training`}
                capacity={available}
                over={!ok}
                segments={[
                    ...liveSegments(live),
                    ...SEGMENTS.map((segment) => ({
                        key: segment.key,
                        kind: segment.kind,
                        label: segmentLabel(option, segment.key, segment.label),
                        legend: segmentLabel(option, segment.key, segment.label),
                        bytes: parts[segment.key],
                    })),
                ]}
            />
            <SummaryLine
                icon={IconMemory}
                className={cn("tabular-nums", !ok && "text-destructive")}
            >
                {ok
                    ? `${gigabytes(option.peak_bytes)} of ${gigabytes(available)} ${memoryLabel}`
                    : `${gigabytes(option.peak_bytes)} needed · only ${gigabytes(available)} ${memoryLabel}`}
                {pool && (
                    <>
                        {" in "}
                        <PoolLink name={pool} align="end" />
                    </>
                )}
            </SummaryLine>
            {live && <LiveModelsWarning live={live} />}
        </>
    );
}

export function PaneHeader({
    id,
    title,
    action,
}: {
    id: string;
    title: string;
    action?: ReactNode;
}) {
    return (
        <div className="flex min-h-12 items-center justify-between gap-3 border-b">
            <h3 id={id} className="font-medium">
                {title}
            </h3>
            {action}
        </div>
    );
}
