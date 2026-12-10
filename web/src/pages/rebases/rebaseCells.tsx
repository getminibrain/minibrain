import { Badge, Link, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import type { ReactNode } from "react";
import type { ModelRow } from "~/api/client";
import type { RebaseInfo, RebaseModelInfo, RebaseSide, RebaseState } from "~/api/rebaseQueries";
import { ModelName } from "~/components/ModelName";
import { PublisherLogo } from "~/components/PublisherLogo";
import {
    ProgressBar,
    type StatusDotState,
    StatusText,
    type Tone,
} from "~/components/models/StatusText";
import { costText } from "~/lib/cost";
import { milliseconds, percent, points } from "~/lib/format";
import { jobHref, modelPageHref, modelVersionHref } from "~/lib/modelLinks";
import { versionLabel } from "../models/detail/makeLive";

type Shown = {
    tone: Tone;
    label: string;
    state?: StatusDotState;
    active?: boolean;
    waiting?: boolean;
};

const STATES: Record<RebaseState, Shown> = {
    skipped: { tone: "neutral", label: "Skipped", state: "stopped" },
    queued: { tone: "neutral", label: "Queued", waiting: true },
    training: { tone: "info", label: "Training", active: true },
    scoring: { tone: "info", label: "Scoring", active: true },
    cancelling: { tone: "warning", label: "Cancelling", active: true },
    paused: { tone: "neutral", label: "Paused", state: "paused" },
    passes: { tone: "success", label: "Passes the rule" },
    below_rule: { tone: "warning", label: "Below the rule" },
    live: { tone: "success", label: "Live", state: "live" },
    failed: { tone: "destructive", label: "Failed" },
    cancelled: { tone: "neutral", label: "Cancelled", state: "stopped" },
    removed: { tone: "neutral", label: "Removed", state: "stopped" },
};

const RUNNING: RebaseState[] = ["queued", "training", "scoring", "cancelling", "paused"];

const STATE_ORDER: RebaseState[] = [
    "passes",
    "live",
    "training",
    "scoring",
    "queued",
    "paused",
    "cancelling",
    "below_rule",
    "failed",
    "cancelled",
    "skipped",
    "removed",
];

export function isRunning(state: RebaseState): boolean {
    return RUNNING.includes(state);
}

export function stateRank(item: RebaseModelInfo): number {
    return STATE_ORDER.indexOf(item.state);
}

function Explained({ tip, children }: { tip: string | null | undefined; children: ReactNode }) {
    if (!tip) {
        return children;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="inline-flex cursor-default">{children}</span>
            </TooltipTrigger>
            <TooltipContent className="max-w-sm whitespace-normal">{tip}</TooltipContent>
        </Tooltip>
    );
}

const NOT_SCORED: Shown = { tone: "neutral", label: "Not scored" };

function unscored(item: RebaseModelInfo): boolean {
    return item.state === "passes" && item.promotion?.scored === false;
}

export function RebaseStatus({ item }: { item: RebaseModelInfo }) {
    const shown = unscored(item) ? NOT_SCORED : STATES[item.state];
    const progress =
        item.state === "training" && item.progress !== null && item.progress !== undefined
            ? item.progress
            : null;
    const text = (
        <StatusText
            tone={shown.tone}
            state={shown.state}
            active={shown.active}
            waiting={shown.waiting}
            progress={progress === null ? null : progress * 100}
        >
            {shown.label}
        </StatusText>
    );
    return (
        <span className="flex flex-col gap-1">
            <Explained tip={item.state === "below_rule" ? null : item.reason}>
                {item.job_id && item.job_kind ? (
                    <Link
                        href={jobHref({ id: item.job_id, kind: item.job_kind })}
                        className="text-inherit hover:underline"
                    >
                        {text}
                    </Link>
                ) : (
                    text
                )}
            </Explained>
            {progress !== null && (
                <ProgressBar value={progress} label={`${item.model_name} rebuild`} />
            )}
        </span>
    );
}

export function ModelCell({ item, row }: { item: RebaseModelInfo; row: ModelRow | undefined }) {
    const title = (
        <ModelName
            name={item.model_name}
            deleted={item.model_deleted}
            className="truncate font-medium"
        />
    );
    return (
        <span className="flex min-w-0 items-center gap-2">
            <PublisherLogo name={item.model_name} custom avatar={row?.avatar} size="sm" />
            {item.model_deleted ? (
                title
            ) : (
                <Link href={modelPageHref(item.model)} className="min-w-0 truncate hover:underline">
                    {title}
                </Link>
            )}
        </span>
    );
}

export function SideCell({
    item,
    side,
    detail,
}: {
    item: RebaseModelInfo;
    side: RebaseSide | null | undefined;
    detail: string;
}) {
    if (!side) {
        return <span className="text-muted-foreground">–</span>;
    }
    const name = versionLabel(side);
    return (
        <span className="flex min-w-0 flex-col">
            <span className="flex items-center gap-2">
                {item.model_deleted ? (
                    name
                ) : (
                    <Link
                        href={modelVersionHref(item.model, side.number)}
                        className="hover:underline"
                    >
                        {name}
                    </Link>
                )}
                {side.live && <Badge variant="success">Live</Badge>}
            </span>
            <span className="truncate text-sm text-muted-foreground">{detail}</span>
        </span>
    );
}

export function ScoreCell({ item }: { item: RebaseModelInfo }) {
    const mine = item.version?.score;
    const theirs = item.source?.score;
    if (mine === null || mine === undefined) {
        return (
            <span className="tabular-nums text-muted-foreground">
                {theirs === null || theirs === undefined ? "–" : `was ${percent(theirs)}`}
            </span>
        );
    }
    const delta = item.delta;
    return (
        <span className="flex flex-col tabular-nums">
            <span>{percent(mine)}</span>
            <span className="text-sm text-muted-foreground">
                {delta === null || delta === undefined
                    ? "No score to compare"
                    : `${points(delta)} vs v${item.source?.number}`}
            </span>
        </span>
    );
}

function compared(mine: string, theirs: string): ReactNode {
    return (
        <span className="flex flex-col tabular-nums">
            <span>{mine}</span>
            <span className="text-sm text-muted-foreground">{`was ${theirs}`}</span>
        </span>
    );
}

export function LatencyCell({ item }: { item: RebaseModelInfo }) {
    const mine = item.version?.latency_p50_ms;
    const theirs = item.source?.latency_p50_ms;
    if (mine === null || mine === undefined) {
        return <span className="tabular-nums text-muted-foreground">–</span>;
    }
    return compared(milliseconds(mine), milliseconds(theirs));
}

export function CostCell({ item }: { item: RebaseModelInfo }) {
    if (!item.version?.cost) {
        return <span className="tabular-nums text-muted-foreground">–</span>;
    }
    return compared(costText(item.version.cost), costText(item.source?.cost));
}

export function RuleCell({ item }: { item: RebaseModelInfo }) {
    if (unscored(item)) {
        return <span className="text-muted-foreground">Not scored</span>;
    }
    if (item.state === "passes" || item.state === "live") {
        return <Badge variant="success">Passes</Badge>;
    }
    if (item.state === "below_rule") {
        return (
            <Explained tip={item.reason}>
                <Badge variant="warning">Below rule</Badge>
            </Explained>
        );
    }
    if (item.state === "skipped" || item.state === "failed" || item.state === "removed") {
        return (
            <span className="line-clamp-2 text-sm whitespace-normal text-muted-foreground">
                {item.reason}
            </span>
        );
    }
    return <span className="text-muted-foreground">–</span>;
}

function summaryOf(rebase: RebaseInfo): Shown {
    const counts = rebase.counts;
    if (counts.rebuilding > 0) {
        const done = counts.models - counts.skipped - counts.rebuilding;
        return {
            tone: "info",
            active: true,
            label: `Rebuilding · ${done} of ${counts.models - counts.skipped} done`,
        };
    }
    if (counts.passes > 0) {
        return {
            tone: "success",
            label:
                counts.passes === 1
                    ? "1 ready to make live"
                    : `${counts.passes} ready to make live`,
        };
    }
    if (counts.live > 0) {
        return { tone: "success", label: "Done" };
    }
    return { tone: "neutral", label: "Done" };
}

export function RebaseSummary({ rebase }: { rebase: RebaseInfo }) {
    const shown = summaryOf(rebase);
    return (
        <StatusText tone={shown.tone} active={shown.active}>
            {shown.label}
        </StatusText>
    );
}
