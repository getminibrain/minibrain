import {
    Badge,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import { DemoBadge } from "~/components/DemoBadge";
import { NeedsTraffic } from "~/components/NeedsTraffic";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { HealthStatus } from "~/components/models/HealthStatus";
import { StatusText, percentOf } from "~/components/models/StatusText";
import { TeardownStatus } from "~/components/models/TeardownStatus";
import { jobHref } from "~/lib/modelLinks";
import { datasetHref } from "~/pages/data/catalogue";
import {
    BASELINE_HINT,
    type CostShown,
    type ListModel,
    type Replica,
    type StatusLine,
    isBaseline,
    liveState,
    pct,
    points,
    replicasOf,
    scoreNote,
    statusLines,
    versionState,
} from "./model";

export function Muted({ children = "—" }: { children?: ReactNode }) {
    return <span className="text-muted-foreground">{children}</span>;
}

const ESTIMATE_HINT =
    "Measured when this version was scored; the last 7 days had too little traffic to measure it.";

export function CostCell({ shown }: { shown: CostShown }) {
    if (!shown) {
        return <Muted />;
    }
    if (shown.thin) {
        return <NeedsTraffic dash={shown.text} className="relative z-10" />;
    }
    const text = <span className="whitespace-nowrap tabular-nums">{shown.text}</span>;
    if (!shown.estimated) {
        return text;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="relative z-10 whitespace-nowrap text-muted-foreground tabular-nums">
                    {shown.text}
                </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">{ESTIMATE_HINT}</TooltipContent>
        </Tooltip>
    );
}

export function ModelAvatar({ model, size = "md" }: { model: ListModel; size?: "md" | "lg" }) {
    return (
        <PublisherLogo
            publisher={model.kind === "base" ? model.row.publisher : null}
            name={model.name}
            size={size}
            custom={model.kind === "custom"}
            avatar={model.row.avatar}
        />
    );
}

const PLACED = "flex min-w-0 max-w-full flex-wrap items-baseline gap-x-1.5";
const WRAPS = "max-w-full items-baseline whitespace-normal";

function PoolSuffix({ pool, joiner = "on" }: { pool?: string | null; joiner?: string }) {
    if (!pool) {
        return null;
    }
    return (
        <span className="max-w-full truncate text-sm text-muted-foreground">
            {`${joiner} `}
            <PoolLink name={pool} className="relative z-10" />
        </span>
    );
}

export function LiveStatus({
    replicas,
    text = "Deployed",
    pool,
}: { replicas: Replica[]; text?: string; pool?: string | null }) {
    const here = pool ? replicas.filter((replica) => replica.pool === pool) : replicas;
    return (
        <span className={PLACED}>
            <ReplicaStatus replicas={here} text={text} />
            <PoolSuffix pool={pool} />
        </span>
    );
}

function ReplicaStatus({ replicas, text }: { replicas: Replica[]; text: string }) {
    const [open, setOpen] = useState(false);
    const label = (
        <StatusText tone="success" state="live">
            {text}
            {replicas.length > 1 && (
                <span className="tabular-nums">{` · ${replicas.length} replicas`}</span>
            )}
        </StatusText>
    );
    if (replicas.length === 0) {
        return label;
    }
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger
                openOnHover
                delay={150}
                render={<button type="button" className="relative z-10 rounded-sm text-left" />}
            >
                {label}
            </PopoverTrigger>
            <PopoverContent align="start" className="w-72" initialFocus={false} finalFocus={false}>
                <span className="flex flex-col gap-0.5">
                    <span className="font-semibold">
                        {replicas.length === 1 ? "Served on" : `${replicas.length} replicas on`}
                    </span>
                    {replicas.map((replica) => (
                        <span key={`${replica.pool}/${replica.host}`}>
                            {"Pool "}
                            <PoolLink name={replica.pool} machine={replica.host} />
                        </span>
                    ))}
                </span>
            </PopoverContent>
        </Popover>
    );
}

function Explained({
    detail,
    href,
    children,
}: {
    detail?: string;
    href?: string;
    children: ReactNode;
}) {
    if (!detail && !href) {
        return children;
    }
    const trigger = href ? (
        <Link
            href={href}
            className="relative z-10 max-w-full rounded-sm text-inherit hover:underline"
        >
            {children}
        </Link>
    ) : (
        <button type="button" className="relative z-10 max-w-full rounded-sm text-left">
            {children}
        </button>
    );
    if (!detail) {
        return trigger;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>{trigger}</TooltipTrigger>
            <TooltipContent className="max-w-sm whitespace-normal">{detail}</TooltipContent>
        </Tooltip>
    );
}

const IN_PROGRESS = new Set(["starting", "training", "transfer"]);

export function StatusLineText({ line, replicas }: { line: StatusLine; replicas: Replica[] }) {
    if (line.kind === "teardown" && line.row.teardown) {
        return (
            <span className="relative z-10">
                <TeardownStatus teardown={line.row.teardown} />
            </span>
        );
    }
    if (line.kind === "health" && line.row.health) {
        return (
            <span className="relative z-10">
                <HealthStatus health={line.row.health} />
            </span>
        );
    }
    if (line.kind === "on") {
        return <LiveStatus replicas={replicas} text={line.text} pool={line.row.deployment.pool} />;
    }
    if (line.tone === null) {
        return <Muted>{line.text}</Muted>;
    }
    const text = (
        <StatusText
            tone={line.tone}
            state={line.state}
            active={IN_PROGRESS.has(line.kind)}
            waiting={line.waiting}
            progress={"progress" in line ? percentOf(line.progress) : null}
            detail={line.detail}
            className={WRAPS}
        >
            <span className="min-w-0 tabular-nums">{line.text}</span>
        </StatusText>
    );
    if (line.kind === "starting") {
        return (
            <span className={PLACED}>
                <Explained detail={line.detail} href={line.href}>
                    {text}
                </Explained>
                {!line.row.deployment.waiting_for && (
                    <PoolSuffix
                        pool={line.row.deployment.pool}
                        joiner={line.row.deployment.waiting ? "in" : "on"}
                    />
                )}
            </span>
        );
    }
    if (line.kind === "training" || line.kind === "transfer") {
        return line.job ? (
            <Link href={jobHref(line.job)} className="relative z-10 hover:underline">
                {text}
            </Link>
        ) : (
            text
        );
    }
    return (
        <Explained detail={line.detail} href={line.href}>
            {text}
        </Explained>
    );
}

export function StatusLines({ model }: { model: ListModel }) {
    const replicas = replicasOf(model);
    return (
        <span className="flex min-w-0 flex-col items-start gap-y-0.5">
            {statusLines(model).map((line) => (
                <StatusLineText key={line.kind} line={line} replicas={replicas} />
            ))}
        </span>
    );
}

export function VersionName({ version }: { version: Pick<ModelVersionRow, "number" | "kind"> }) {
    if (!isBaseline(version)) {
        return <span className="tabular-nums">{`v${version.number}`}</span>;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="relative z-10 tabular-nums">
                    {`v${version.number} · Baseline`}
                </span>
            </TooltipTrigger>
            <TooltipContent>{BASELINE_HINT}</TooltipContent>
        </Tooltip>
    );
}

export function ScoreBadge({ model, version }: { model: ListModel; version: ModelVersionRow }) {
    const note = scoreNote(model, version);
    if (!note) {
        return null;
    }
    if (note.kind === "beats") {
        return <Badge variant="success">{`${points(note.delta)} vs live`}</Badge>;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Badge variant="neutral" className="relative z-10" tabIndex={0}>
                    misses deploy rule
                </Badge>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">{note.reason}</TooltipContent>
        </Tooltip>
    );
}

function LiveVersionStatus({ row, replicas }: { row: ModelRow; replicas: Replica[] }) {
    const live = liveState(row);
    if (live.tone === "success") {
        return <LiveStatus replicas={replicas} text={live.text} />;
    }
    return (
        <StatusText tone={live.tone} state={live.state} active={live.active} waiting={live.waiting}>
            {live.text}
        </StatusText>
    );
}

export function VersionStatus({
    row,
    version,
    replicas,
}: {
    row: ModelRow;
    version: ModelVersionRow;
    replicas: Replica[];
}) {
    if (version.health) {
        return (
            <span className="relative z-10">
                <HealthStatus health={version.health} />
            </span>
        );
    }
    const state = versionState(version);
    if (version.live) {
        return <LiveVersionStatus row={row} replicas={replicas} />;
    }
    if (version.status === "training" || version.status === "evaluating") {
        const share =
            version.progress === null || version.progress === undefined
                ? ""
                : ` · ${Math.round(version.progress * 100)}%`;
        return (
            <span className="flex items-center gap-2 whitespace-nowrap">
                <StatusText
                    tone={state.tone}
                    state={version.paused ? "paused" : undefined}
                    active
                    waiting={version.queued}
                    progress={percentOf(version.progress)}
                >
                    <span className="tabular-nums">{`${state.label}${share}`}</span>
                </StatusText>
                {version.job_id && (
                    <Link
                        href={jobHref({
                            id: version.job_id,
                            kind: version.status === "training" ? "train" : "eval",
                        })}
                        className="relative z-10 text-sm text-muted-foreground tabular-nums hover:text-foreground hover:underline"
                    >
                        {`Job #${version.job_id}`}
                    </Link>
                )}
            </span>
        );
    }
    const text = (
        <StatusText
            tone={state.tone}
            active={version.status === "deleting"}
            detail={version.status === "failed" ? version.error : null}
        >
            {state.label}
        </StatusText>
    );
    if (version.status === "failed") {
        return (
            <Explained detail={version.error || "The job failed without a message."}>
                {text}
            </Explained>
        );
    }
    return text;
}

export function DataCell({ dataset }: { dataset: ModelRow["dataset"] }) {
    if (!dataset) {
        return <Muted />;
    }
    const newer = dataset.latest !== null && dataset.latest !== (dataset.version ?? 0);
    return (
        <div className="flex min-w-0 flex-col">
            <span className="flex min-w-0 items-center gap-2">
                <Link
                    href={datasetHref(dataset.key)}
                    className="relative z-10 truncate text-foreground hover:underline"
                >
                    {dataset.name}
                </Link>
                <DemoBadge demo={dataset.demo} />
            </span>
            <span className="truncate text-sm text-muted-foreground tabular-nums">
                {dataset.version !== null ? `v${dataset.version}` : "not trained yet"}
                {newer && <span className="text-warning">{` · v${dataset.latest} available`}</span>}
            </span>
        </div>
    );
}

export function ScoreGain({ value, versus }: { value: number; versus: string }) {
    const tone =
        value > 0.0005
            ? "text-success"
            : value < -0.0005
              ? "text-destructive"
              : "text-muted-foreground";
    return (
        <span className="text-sm text-muted-foreground tabular-nums">
            <span className={tone}>{points(value)}</span>
            {` vs ${versus}`}
        </span>
    );
}

export function ScoreFacts({ rows }: { rows: [string, number | null | undefined][] }) {
    return (
        <span className="grid grid-cols-[auto_auto] gap-x-4 gap-y-1 tabular-nums">
            {rows.map(([label, value]) => (
                <span key={label} className="contents">
                    <span>{label}</span>
                    <span className="text-right">{pct(value)}</span>
                </span>
            ))}
        </span>
    );
}
