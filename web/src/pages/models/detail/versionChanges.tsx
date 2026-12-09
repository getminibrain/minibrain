import { useQuery } from "@tanstack/react-query";
import { Link, SegmentedTabs, Tooltip, TooltipContent, TooltipTrigger, cn } from "obp-ui";
import { useState } from "react";
import { type ExampleAnswer, type VersionInfo, api, unwrap } from "~/api/client";
import { keys } from "~/api/queries";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { count, percent } from "~/lib/format";
import { evaluationHref } from "~/lib/modelLinks";
import { Clipped } from "./facts";
import { type Peers, type Phase, UNSCORED, pts, referenceOf } from "./versionState";

const SHOWN_LABELS = 8;
const NO_ROWS = "Per-row results aren't available for this version.";

export function useAnswers(slug: string, number: number, against: number | null, enabled: boolean) {
    return useQuery({
        queryKey: [...keys.answers(slug, number), against],
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/versions/{number}/answers", {
                    params: {
                        path: { name: slug, number },
                        query: against === null ? {} : { against },
                    },
                }),
            ),
        enabled,
        retry: false,
    });
}

type Verdict = "better" | "worse" | "same";

export function verdictOf(answer: ExampleAnswer, metric: string | null | undefined): Verdict {
    if (!answer.live || !metric) {
        return "same";
    }
    const mine = answer.version.scores[metric] ?? 0;
    const theirs = answer.live.scores[metric] ?? 0;
    if (mine > theirs + 1e-9) {
        return "better";
    }
    return mine < theirs - 1e-9 ? "worse" : "same";
}

function Answered({
    label,
    value,
    right,
}: { label: string; value: string; right: boolean | null }) {
    return (
        <div className="flex min-w-0 flex-col">
            <span className="text-sm text-muted-foreground">{label}</span>
            <span
                className={cn(
                    "line-clamp-3 font-mono text-sm break-words",
                    right === false ? "text-destructive" : "text-foreground",
                )}
            >
                {value || "–"}
                {right !== null && (
                    <span className="sr-only">{right ? " (right)" : " (wrong)"}</span>
                )}
            </span>
        </div>
    );
}

export function inputOf(answer: ExampleAnswer): string {
    return answer.messages.filter((turn) => turn.role === "user").at(-1)?.content ?? "";
}

function rightOf(metric: string | null | undefined) {
    return (scores: Record<string, number>) =>
        metric && metric in scores ? scores[metric] >= 0.999 : null;
}

export function ExampleList({
    rows,
    mine,
    theirs,
    metric,
}: {
    rows: ExampleAnswer[];
    mine: string;
    theirs: string;
    metric: string | null | undefined;
}) {
    const right = rightOf(metric);
    return (
        <ul className="flex flex-col divide-y rounded-md border">
            {rows.map((answer, index) => (
                <li key={`${index}-${answer.expected}`} className="flex flex-col gap-2 px-3 py-2.5">
                    <span className="line-clamp-2 min-w-0 break-words">{inputOf(answer)}</span>
                    <div className="grid gap-3 sm:grid-cols-3">
                        <Answered label="Expected" value={answer.expected} right={null} />
                        <Answered
                            label={mine}
                            value={answer.version.answer}
                            right={right(answer.version.scores)}
                        />
                        <Answered
                            label={theirs}
                            value={answer.live?.answer ?? ""}
                            right={answer.live ? right(answer.live.scores) : null}
                        />
                    </div>
                </li>
            ))}
        </ul>
    );
}

export type LabelChange = { label: string; mine: number; theirs: number | null; moved: number };

function recall(item: { support: number; correct: number }): number {
    return item.support > 0 ? item.correct / item.support : 0;
}

function labelChanges(version: VersionInfo, reference: VersionInfo | null): LabelChange[] {
    const theirs = new Map((reference?.held_out?.labels ?? []).map((item) => [item.label, item]));
    return (version.held_out?.labels ?? [])
        .filter((item) => item.support > 0)
        .map((item) => {
            const other = theirs.get(item.label);
            return {
                label: item.label,
                mine: recall(item),
                theirs: other ? recall(other) : null,
                moved: item.correct - (other?.correct ?? 0),
            };
        })
        .sort(
            (left, right) =>
                Math.abs(right.moved) - Math.abs(left.moved) ||
                Math.abs(right.mine - (right.theirs ?? 0)) -
                    Math.abs(left.mine - (left.theirs ?? 0)) ||
                left.label.localeCompare(right.label),
        );
}

export function worstLabels(version: VersionInfo, reference: VersionInfo | null): LabelChange[] {
    const theirs = new Map((reference?.held_out?.labels ?? []).map((item) => [item.label, item]));
    return (version.held_out?.labels ?? [])
        .filter((item) => item.support > 0)
        .map((item) => {
            const other = theirs.get(item.label);
            return {
                label: item.label,
                mine: recall(item),
                theirs: other && other.support > 0 ? recall(other) : null,
                moved: item.correct - (other?.correct ?? 0),
            };
        })
        .sort((left, right) => left.mine - right.mine || left.label.localeCompare(right.label));
}

export function fieldChanges(version: VersionInfo, reference: VersionInfo | null): LabelChange[] {
    const theirs = new Map((reference?.held_out?.fields ?? []).map((item) => [item.field, item]));
    return (version.held_out?.fields ?? [])
        .map((item) => ({
            label: item.field,
            mine: item.accuracy,
            theirs: theirs.get(item.field)?.accuracy ?? null,
            moved: 0,
        }))
        .sort((left, right) => left.mine - right.mine || left.label.localeCompare(right.label));
}

function changeTone(delta: number, text: string): string {
    if (text.startsWith("±")) {
        return "text-muted-foreground";
    }
    return delta > 0 ? "text-success" : "text-destructive";
}

export function LabelBar({
    change,
    mine,
    theirs,
}: {
    change: LabelChange;
    mine: string;
    theirs: string | null;
}) {
    const against = theirs === null ? null : change.theirs;
    const delta = change.mine - (against ?? change.mine);
    const text = pts(delta);
    const tip = [
        `${mine} ${percent(change.mine)}`,
        against === null ? null : `${theirs} ${percent(against)}`,
    ]
        .filter(Boolean)
        .join(", ");
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <li className="grid h-7 grid-cols-[minmax(0,9rem)_minmax(0,1fr)_5.5rem] items-center gap-3">
                    <span className="truncate font-mono text-sm">{change.label}</span>
                    <span className="relative h-2 rounded-sm bg-secondary" aria-hidden="true">
                        <span
                            className="absolute inset-y-0 left-0 rounded-sm bg-primary"
                            style={{ width: `${change.mine * 100}%` }}
                        />
                        {against !== null && (
                            <span
                                className="absolute -inset-y-1 w-0.5 -translate-x-1/2 bg-foreground"
                                style={{ left: `${against * 100}%` }}
                            />
                        )}
                    </span>
                    <span className="text-right text-sm whitespace-nowrap tabular-nums">
                        {percent(change.mine)}
                        {against !== null && (
                            <>
                                {" "}
                                <span className={changeTone(delta, text)}>
                                    {text.replace(" pts", "")}
                                </span>
                                <span className="sr-only">{` points vs ${theirs}`}</span>
                            </>
                        )}
                    </span>
                </li>
            </TooltipTrigger>
            <TooltipContent>{`${change.label}: ${tip}`}</TooltipContent>
        </Tooltip>
    );
}

export function Breakdown({
    version,
    reference,
}: {
    version: VersionInfo;
    reference: { version: VersionInfo; label: string } | null;
}) {
    const labels = (version.held_out?.labels ?? []).length > 0;
    const against = reference?.version ?? null;
    const shown = (labels ? labelChanges(version, against) : fieldChanges(version, against)).slice(
        0,
        SHOWN_LABELS,
    );
    if (shown.length === 0) {
        return null;
    }
    const mine = `v${version.number}`;
    const what = labels ? "recall by label" : "accuracy by field";
    const versus = reference ? `, ${mine} vs ${reference.label}` : "";
    return (
        <div className="flex flex-col gap-2 border-t px-panel py-3">
            <h3 className="flex items-baseline gap-2 font-medium">
                {labels ? "By label" : "By field"}
                <span className="text-sm font-normal text-muted-foreground">{`${what}${versus}`}</span>
            </h3>
            <ul
                className="grid content-start gap-x-10 gap-y-1 md:grid-cols-2"
                aria-label={`${what}${versus}`}
            >
                {shown.map((change) => (
                    <LabelBar
                        key={change.label}
                        change={change}
                        mine={mine}
                        theirs={reference?.label ?? null}
                    />
                ))}
            </ul>
        </div>
    );
}

type RowKind = "fixed" | "broke" | "wrong";

const ROW_LABELS: Record<RowKind, string> = { fixed: "Fixed", broke: "Broke", wrong: "Wrong" };

const ROW_TIPS: Record<RowKind, (mine: string, theirs: string) => string> = {
    fixed: (mine, theirs) => `Held-out rows ${mine} gets right and ${theirs} got wrong.`,
    broke: (mine, theirs) => `Held-out rows ${mine} gets wrong and ${theirs} got right.`,
    wrong: (mine) => `Held-out rows ${mine} does not get fully right.`,
};

const EMPTY: Record<RowKind, (mine: string, theirs: string) => string> = {
    fixed: (mine, theirs) => `${mine} fixed nothing ${theirs} got wrong.`,
    broke: (mine, theirs) => `${mine} broke nothing ${theirs} got right.`,
    wrong: (mine) => `${mine} gets every held-out row right.`,
};

function AnswerText({ value, right }: { value: string; right: boolean | null }) {
    return (
        <span
            className={cn(
                "min-w-0 truncate font-mono text-sm",
                right === true && "text-success",
                right === false && "text-destructive",
            )}
        >
            {value || "–"}
            {right !== null && <span className="sr-only">{right ? " (right)" : " (wrong)"}</span>}
        </span>
    );
}

const THREE = "grid-cols-[minmax(0,1fr)_minmax(0,11rem)_minmax(0,11rem)]";
const FOUR = "grid-cols-[minmax(0,1fr)_minmax(0,11rem)_minmax(0,11rem)_minmax(0,11rem)]";

function RowList({
    rows,
    mine,
    theirs,
    metric,
    empty,
}: {
    rows: ExampleAnswer[];
    mine: string;
    theirs: string | null;
    metric: string | null | undefined;
    empty: string;
}) {
    const right = rightOf(metric);
    const columns = theirs ? FOUR : THREE;
    return (
        <div className="flex h-60 flex-col">
            <div
                className={cn(
                    "grid h-8 shrink-0 items-center gap-4 border-b bg-muted px-panel text-sm text-muted-foreground",
                    columns,
                )}
            >
                <span>Input</span>
                <span>Expected</span>
                <span>{mine}</span>
                {theirs && <span>{theirs}</span>}
            </div>
            {rows.length === 0 ? (
                <p className="flex flex-1 items-center justify-center px-panel text-muted-foreground">
                    {empty}
                </p>
            ) : (
                <ul className="flex-1 divide-y overflow-y-auto">
                    {rows.map((answer, index) => (
                        <li
                            key={`${index}-${answer.expected}`}
                            className={cn("grid h-10 items-center gap-4 px-panel", columns)}
                        >
                            <Clipped text={inputOf(answer)} />
                            <AnswerText value={answer.expected} right={null} />
                            <AnswerText
                                value={answer.version.answer}
                                right={right(answer.version.scores)}
                            />
                            {theirs && (
                                <AnswerText
                                    value={answer.live?.answer ?? ""}
                                    right={answer.live ? right(answer.live.scores) : null}
                                />
                            )}
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

function rowsOf(examples: ExampleAnswer[], metric: string | null | undefined, kind: RowKind) {
    if (kind === "wrong") {
        const right = rightOf(metric);
        return examples.filter((answer) => right(answer.version.scores) === false);
    }
    const wanted = kind === "fixed" ? "better" : "worse";
    return examples.filter((answer) => verdictOf(answer, metric) === wanted);
}

function unavailableRows(version: VersionInfo, phase: Phase, builder: boolean): string | null {
    if (UNSCORED.includes(phase)) {
        return `Shown once v${version.number} is scored.`;
    }
    if (phase !== "ready" || version.score === null) {
        return `v${version.number} has no scores to show.`;
    }
    return builder ? null : "Answer-level results are shown to builders.";
}

export function compareBlocked(
    version: VersionInfo,
    phase: Phase,
    peers: Peers,
    builder: boolean,
): boolean {
    return unavailableRows(version, phase, builder) !== null || !referenceOf(peers);
}

export function AnswerRows({
    slug,
    version,
    phase,
    peers,
}: {
    slug: string;
    version: VersionInfo;
    phase: Phase;
    peers: Peers;
}) {
    const can = useCan();
    const reference = referenceOf(peers);
    const blocked = unavailableRows(version, phase, can.build);
    const answers = useAnswers(slug, version.number, reference?.version.number ?? null, !blocked);
    const [picked, setPicked] = useState<RowKind | null>(null);
    const mine = `v${version.number}`;
    const theirs = reference?.label ?? "";
    const examples = answers.data?.examples ?? [];
    const metric = answers.data?.metric;
    const kinds: RowKind[] = reference ? ["fixed", "broke", "wrong"] : ["wrong"];
    const kind = picked !== null && kinds.includes(picked) ? picked : kinds[0];
    const tabs = kinds.map((item) => ({
        key: item,
        label: answers.isSuccess
            ? `${ROW_LABELS[item]} ${count(rowsOf(examples, metric, item).length)}`
            : ROW_LABELS[item],
        tip: ROW_TIPS[item](mine, theirs),
    }));
    return (
        <div className="flex flex-col border-t">
            <div className="flex h-12 items-center justify-between gap-3 px-panel">
                <span className="flex items-center gap-3">
                    <h3 className="font-medium">Rows</h3>
                    {!blocked && (
                        <SegmentedTabs
                            size="sm"
                            tabs={tabs}
                            active={kind}
                            onSelect={(next) => setPicked(next as RowKind)}
                        />
                    )}
                </span>
                {!blocked && (
                    <Link
                        href={evaluationHref(slug, "failures")}
                        className="text-sm text-primary hover:underline"
                    >
                        Where it fails
                    </Link>
                )}
            </div>
            {answers.error ? (
                <div className="border-t px-panel py-2">
                    <ErrorLine error={answers.error} onRetry={answers.refetch} />
                </div>
            ) : null}
            {blocked ? (
                <p className="flex h-24 items-center justify-center border-t px-panel text-muted-foreground">
                    {blocked}
                </p>
            ) : answers.isLoading ? (
                <SkeletonRows
                    label="Comparing answers"
                    rows={5}
                    columns={["fill", "w-24", "w-24", "w-24"]}
                    className="h-60 border-t"
                    rowClassName="h-10 shrink-0 px-panel"
                />
            ) : (
                <div className="border-t">
                    <RowList
                        rows={rowsOf(examples, metric, kind)}
                        mine={mine}
                        theirs={kind === "wrong" || !reference ? null : theirs}
                        metric={metric}
                        empty={examples.length === 0 ? NO_ROWS : EMPTY[kind](mine, theirs)}
                    />
                </div>
            )}
        </div>
    );
}
