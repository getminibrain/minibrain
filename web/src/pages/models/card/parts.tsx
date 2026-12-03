import { Card, CardContent } from "obp-ui";
import type { ReactNode } from "react";
import type { components } from "~/api/schema";
import { CopyButton } from "~/components/CopyButton";
import { PoolLink } from "~/components/PoolLink";
import { deltaPoints } from "~/lib/format";
import { metricName } from "~/lib/metrics";
import { exactTime } from "~/lib/time";

export type Schemas = components["schemas"];

export type ModelCard = Schemas["ModelCard"];

type Run = Schemas["CardRun"];

export type Variant = "success" | "info" | "approval" | "neutral" | "warning" | "destructive";

export const NO_DATA = "No data yet.";

export function scoreWord(card: ModelCard): string {
    const metric = card.evaluation.metric;
    return !metric || metric === "label_accuracy" ? "accuracy" : metricName(metric).toLowerCase();
}

export const NONE = "–";

export function when(value: string | null | undefined): string {
    return value ? exactTime(value) : NONE;
}

export function Mono({ children }: { children: ReactNode }) {
    return <span className="font-mono break-words">{children}</span>;
}

export function HashText({ children }: { children: ReactNode }) {
    return <span className="font-mono break-all">{children}</span>;
}

export function Hash({ value, label }: { value: string | null | undefined; label: string }) {
    if (!value) {
        return <span className="text-muted-foreground">Not recorded</span>;
    }
    return (
        <span className="inline-flex max-w-full items-center gap-1">
            <HashText>{value}</HashText>
            <CopyButton value={value} label={`Copy ${label}`} />
        </span>
    );
}

export function Subhead({ title, caption }: { title: string; caption?: string }) {
    return (
        <div className="flex flex-col gap-0.5 pt-2">
            <h3 className="text-base font-semibold">{title}</h3>
            {caption && <p className="text-sm text-muted-foreground">{caption}</p>}
        </div>
    );
}

export function Panel({ children }: { children: ReactNode }) {
    return (
        <Card>
            <CardContent>{children}</CardContent>
        </Card>
    );
}

export function Muted({ children }: { children: ReactNode }) {
    return <p className="text-muted-foreground">{children}</p>;
}

export function Numeric({ value }: { value: string | number }) {
    return <span className="tabular-nums">{value}</span>;
}

export function decimal(value: number | null | undefined): string {
    return value === null || value === undefined ? NONE : value.toFixed(3);
}

function seconds(value: number | null | undefined): string {
    if (value === null || value === undefined) {
        return NONE;
    }
    const minutes = Math.floor(value / 60);
    const rest = Math.round(value % 60);
    return minutes ? `${minutes} min ${rest} s` : `${rest} s`;
}

export function points(amount: number): string {
    return deltaPoints(amount);
}

export function runFacts(run: Run | null | undefined): [string, ReactNode][] {
    if (!run) {
        return [["Job", "Not recorded"]];
    }
    return [
        ["Started", when(run.started_at)],
        ["Finished", when(run.finished_at)],
        ["Duration", <Numeric key="duration" value={seconds(run.duration_seconds)} />],
        ["Device", run.device ?? NONE],
        [
            "Pool",
            run.pool ? (
                <PoolLink key="pool" name={run.pool} machine={run.machine} />
            ) : run.machine ? (
                <Mono key="machine">{run.machine}</Mono>
            ) : (
                NONE
            ),
        ],
        ["Job", <Mono key="job">{`#${run.job_id}`}</Mono>],
    ];
}
