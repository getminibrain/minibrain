import { IconChevronDown, IconMessage, IconTag } from "@tabler/icons-react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
    Button,
    DataGrid,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useEffect, useState } from "react";
import { type QueryResponse, api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { SkeletonRecords } from "~/components/Skeletons";
import { StatusText } from "~/components/models/StatusText";
import { count, errorText } from "~/lib/format";
import { sqlMessage } from "~/lib/sqlError";
import { rowSummary } from "./DatasetDetail";
import {
    type Finding,
    type Fix,
    type FixContext,
    type FixEffect,
    QualityChecks,
    QualityOverview,
    verdictOf,
} from "./QualityTab";
import { RowsPreview, type View } from "./RowsPreview";
import { DEFAULT_VIEW, TranscriptsView, type Viewpoint, useQueryTranscripts } from "./Transcripts";
import { resultColumns } from "./resultColumns";
import { ANSWER, answerRecord } from "./roles";
import type { Recogniser, Steps } from "./steps";

export type QueryShape = components["schemas"]["QueryShapeInfo"];
export type PreviewView = View;
type PairColumn = QueryShape["missing"][number];

const PREVIEW_ROWS = 50;
const SETTLE_MS = 500;
const PAUSED_SETTLE_MS = 1500;
const STOP_GRACE_MS = 100;
export const AUTO_RUN_ROWS = 1_000_000;
const PAIR: PairColumn[] = ["input", "label"];

function runName(): string {
    return `editor-${Math.random().toString(36).slice(2, 12)}`;
}

function stopRun(run: string) {
    api.DELETE("/api/query/runs/{run}", { params: { path: { run } } }).catch(() => undefined);
}

const turns = new Map<string, number>();

function stopOnAbort(run: string, signal: AbortSignal) {
    const turn = (turns.get(run) ?? 0) + 1;
    turns.set(run, turn);
    signal.addEventListener(
        "abort",
        () =>
            window.setTimeout(() => {
                if (turns.get(run) === turn) {
                    stopRun(run);
                }
            }, STOP_GRACE_MS),
        { once: true },
    );
}

function fetchRows(
    dataset: string | null,
    sql: string,
    run: string,
    signal: AbortSignal,
    rows = PREVIEW_ROWS,
) {
    stopOnAbort(run, signal);
    const body = { sql, run, rows };
    return unwrap(
        dataset
            ? api.POST("/api/datasets/{slug}/query", {
                  params: { path: { slug: dataset } },
                  body,
                  signal,
              })
            : api.POST("/api/query", { body, signal }),
    );
}

async function fetchCount(dataset: string | null, sql: string, run: string, signal: AbortSignal) {
    const found = await fetchRows(dataset, `SELECT count(*) FROM (\n${sql}\n)`, run, signal, 1);
    const total = Number(found.rows[0]?.[0]);
    return Number.isFinite(total) ? total : null;
}

function fetchShape(
    dataset: string | null,
    sql: string,
    run: string,
    signal: AbortSignal,
    recognisers: Recogniser[],
) {
    stopOnAbort(run, signal);
    const body = { sql, run, recognisers };
    return unwrap(
        dataset
            ? api.POST("/api/datasets/{slug}/query/shape", {
                  params: { path: { slug: dataset } },
                  body,
                  signal,
              })
            : api.POST("/api/query/shape", { body, signal }),
    );
}

export function useSettled(
    live: string | null,
    immediate: boolean,
    auto: boolean,
    paused: boolean,
) {
    const [settled, setSettled] = useState(auto ? live : null);
    const [asked, setAsked] = useState<string | null>(null);
    useEffect(() => {
        if (!auto) {
            return;
        }
        if (immediate) {
            setSettled(live);
            return;
        }
        const timer = window.setTimeout(
            () => setSettled(live),
            paused ? PAUSED_SETTLE_MS : SETTLE_MS,
        );
        return () => window.clearTimeout(timer);
    }, [live, immediate, auto, paused]);
    return {
        settled,
        pausing: auto && !immediate && paused && live !== settled,
        stale: !auto && live !== null && live !== (asked ?? settled),
        runNow: (text: string, from: string | null = text) => {
            setSettled(text.trim() || null);
            setAsked(from);
        },
    };
}

export function useLivePreview(
    sql: string | null,
    dataset: string | null,
    filtered: string | null = null,
    recognisers: Recogniser[] = [],
) {
    const [run] = useState(runName);
    const rowsRun = `${run}.rows`;
    const shapeRun = `${run}.shape`;
    const countRun = `${run}.count`;
    const rowsSql = filtered ?? sql;
    const rows = useQuery({
        queryKey: ["query-preview", dataset, rowsSql, "rows"],
        queryFn: ({ signal }) => fetchRows(dataset, rowsSql ?? "", rowsRun, signal),
        enabled: sql !== null,
        placeholderData: keepPreviousData,
        retry: false,
        staleTime: 60_000,
        gcTime: 60_000,
    });
    const shape = useQuery({
        queryKey: ["query-preview", dataset, sql, "shape", recognisers],
        queryFn: ({ signal }) => fetchShape(dataset, sql ?? "", shapeRun, signal, recognisers),
        enabled: sql !== null,
        placeholderData: keepPreviousData,
        retry: false,
        staleTime: 60_000,
        gcTime: 60_000,
    });
    const focused = useQuery({
        queryKey: ["query-preview", dataset, filtered, "count"],
        queryFn: ({ signal }) => fetchCount(dataset, filtered ?? "", countRun, signal),
        enabled: sql !== null && filtered !== null,
        retry: false,
        staleTime: 60_000,
        gcTime: 60_000,
    });
    useEffect(() => {
        if (sql === null) {
            stopRun(rowsRun);
            stopRun(shapeRun);
            stopRun(countRun);
        }
    }, [sql, rowsRun, shapeRun, countRun]);
    useEffect(
        () => () => {
            stopRun(rowsRun);
            stopRun(shapeRun);
            stopRun(countRun);
        },
        [rowsRun, shapeRun, countRun],
    );
    const current = sql !== null;
    const result = current ? rows.data : undefined;
    const counted = current && !shape.isPlaceholderData ? shape.data : undefined;
    return {
        sql,
        run,
        filtered: current && filtered !== null,
        filteredRows: current && filtered !== null ? (focused.data ?? undefined) : undefined,
        filteredCounting: current && filtered !== null && focused.isFetching,
        rerun: () => {
            rows.refetch();
            shape.refetch();
            if (filtered !== null) {
                focused.refetch();
            }
        },
        result,
        running: current && rows.isFetching,
        error: current && !rows.isPlaceholderData ? rows.error : null,
        shape: current ? shape.data : undefined,
        counted,
        counting: current && shape.isFetching,
        missing: result ? missingColumns(result) : [],
    };
}

type LivePreview = ReturnType<typeof useLivePreview>;

function missingColumns(result: QueryResponse): PairColumn[] {
    return result.columns.includes("messages")
        ? []
        : PAIR.filter((name) => !result.columns.includes(name));
}

function missingText(missing: PairColumn[]): string {
    return missing.length === 2
        ? "No input or label column: return columns named input and label"
        : `No ${missing[0]} column: return one named ${missing[0]}`;
}

function shapeSummary(shape: QueryShape | undefined): string | null {
    if (!shape?.quality) {
        return null;
    }
    return `${plain(shape.rows, "row")} · ${plain(shape.quality.labels, "label")}`;
}

function plain(value: number, noun: string): string {
    return `${count(value)} ${noun}${value === 1 ? "" : "s"}`;
}

function ShapeStrip({
    preview,
    waiting,
    onQuality,
}: {
    preview: LivePreview;
    waiting: string | null;
    onQuality: () => void;
}) {
    const { shape, missing } = preview;
    if (waiting) {
        return <span className="text-muted-foreground">{waiting}</span>;
    }
    if (preview.sql === null) {
        return <span className="text-muted-foreground">No query to run yet</span>;
    }
    if (missing.length > 0) {
        return <StatusText tone="warning">{missingText(missing)}</StatusText>;
    }
    if (!shape?.quality) {
        return preview.counting ? (
            <span className="text-muted-foreground">Counting rows…</span>
        ) : null;
    }
    const verdict = shape.checks ? verdictOf(shape.checks) : null;
    return (
        <span
            className={cn(
                "flex min-w-0 items-center gap-2 tabular-nums",
                preview.counting && "text-muted-foreground",
            )}
        >
            <span className="shrink-0">{shapeSummary(shape)}</span>
            {verdict && (
                <>
                    <span aria-hidden="true" className="text-muted-foreground">
                        ·
                    </span>
                    <button
                        type="button"
                        onClick={onQuality}
                        className="min-w-0 rounded-sm outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                    >
                        <StatusText tone={verdict.tone} className="min-w-0">
                            <span className="truncate">{verdict.text}</span>
                        </StatusText>
                    </button>
                </>
            )}
        </span>
    );
}

function recordsOf(result: QueryResponse | undefined): Record<string, string | null>[] {
    if (!result) {
        return [];
    }
    return result.rows.map((row) =>
        Object.fromEntries(result.columns.map((column, index) => [column, row[index]])),
    );
}

type Role = "input" | "label";

function RoleMenu({
    name,
    onPick,
}: { name: string; onPick: (column: string, role: Role) => void }) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <button
                    type="button"
                    aria-label={`Use ${name} as`}
                    className="inline-flex items-center gap-1 rounded-md font-mono outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                >
                    {name}
                    <IconChevronDown className="size-3.5 text-muted-foreground" />
                </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-48">
                <DropdownMenuItem onSelect={() => onPick(name, "input")}>
                    <IconMessage />
                    Use as input
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => onPick(name, "label")}>
                    <IconTag />
                    Use as answer
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export type Focus = { check: string; title: string; majority: string | null };

export type QualityProps = {
    dataset: string | null;
    context: FixContext;
    effect: FixEffect | null;
    focus: Focus | null;
    canFix: boolean;
    fixReady: boolean;
    onShowRows: (check: Finding) => void;
    onShowAll: () => void;
    onFix: (fix: Fix) => void;
};

function FocusBar({
    focus,
    rows,
    onShowAll,
}: {
    focus: Focus;
    rows: number | undefined;
    onShowAll: () => void;
}) {
    const shown = rows === undefined ? "rows" : plain(rows, "row");
    return (
        <>
            <span className="min-w-0 truncate tabular-nums">
                {`Showing ${shown} with ${focus.title.toLowerCase()}`}
            </span>
            <Button variant="link" size="sm" className="h-auto px-0" onClick={onShowAll}>
                Show all
            </Button>
        </>
    );
}

export type TranscriptProps = {
    dataset: string | null;
    steps: Steps;
    models: { slug: string; name: string }[];
};

export function EditorTranscripts({
    preview,
    transcripts,
}: {
    preview: LivePreview;
    transcripts: TranscriptProps;
}) {
    const [view, setView] = useState<Viewpoint>(DEFAULT_VIEW);
    const found = useQueryTranscripts({
        dataset: transcripts.dataset,
        sql: preview.missing.length > 0 ? null : preview.sql,
        steps: transcripts.steps,
        view,
        run: `${preview.run}.transcripts`,
        enabled: true,
    });
    if (preview.sql === null) {
        return <p className="px-3 py-2 text-muted-foreground">No query to run yet.</p>;
    }
    return (
        <TranscriptsView
            data={found.data}
            loading={found.isFetching}
            error={found.error}
            models={transcripts.models}
            onView={setView}
        />
    );
}

export function QueryPreviewPanel({
    preview,
    view,
    onView,
    idle,
    waiting,
    pickable,
    onPick,
    focus: focusing,
    onShowAll,
    errorElsewhere,
    onOpenQuality,
}: {
    preview: LivePreview;
    view: View;
    onView: (view: View) => void;
    idle: string;
    waiting: string | null;
    pickable?: string[];
    onPick?: (column: string, role: Role) => void;
    focus: Focus | null;
    onShowAll: () => void;
    errorElsewhere?: string;
    onOpenQuality: () => void;
}) {
    const { result } = preview;
    const records = recordsOf(result);
    const paired = preview.missing.length === 0 && Boolean(result?.columns.includes("input"));
    const empty = preview.sql === null ? (waiting ?? idle) : "The query returned no rows.";
    const loading = preview.sql !== null && !result && preview.running;
    const focus = preview.filtered ? focusing : null;
    return (
        <RowsPreview
            records={paired ? records.map(answerRecord) : records}
            total={focus ? preview.filteredRows : preview.counted?.rows}
            counting={focus ? preview.filteredCounting : preview.counting && !preview.counted}
            idle={preview.sql === null}
            loading={loading}
            error={preview.error}
            errorText={preview.error ? sqlMessage(errorText(preview.error)) : undefined}
            errorElsewhere={errorElsewhere}
            marked={[paired ? ANSWER : "label"]}
            summary={paired ? rowSummary : undefined}
            empty={empty}
            view={view}
            onView={onView}
            controlsBelow
            strip={<ShapeStrip preview={preview} waiting={waiting} onQuality={onOpenQuality} />}
            bar={
                focus ? (
                    <FocusBar focus={focus} rows={preview.filteredRows} onShowAll={onShowAll} />
                ) : undefined
            }
            table={
                result ? (
                    <DataGrid
                        columns={resultColumns(
                            result,
                            (name) =>
                                onPick && pickable?.includes(name) ? (
                                    <RoleMenu name={name} onPick={onPick} />
                                ) : null,
                            paired,
                        )}
                        rows={result.rows}
                        maxHeight="100%"
                        minWidth={result.columns.length > 4 ? "min-w-[960px]" : undefined}
                        empty={empty}
                    />
                ) : loading ? (
                    <SkeletonRecords label="Loading rows" />
                ) : (
                    <p className="px-3 py-2 text-muted-foreground">{empty}</p>
                )
            }
        />
    );
}

function actionableOf(preview: LivePreview, quality: QualityProps): boolean {
    const columns = preview.result?.columns ?? [];
    return (
        preview.missing.length === 0 &&
        columns.includes("input") &&
        columns.includes("label") &&
        quality.canFix
    );
}

export function QueryOverview({
    preview,
    quality,
    children,
}: {
    preview: LivePreview;
    quality: QualityProps;
    children?: ReactNode;
}) {
    return (
        <QualityOverview
            stale={Boolean(preview.error)}
            shape={preview.counted}
            counting={preview.counting}
            dataset={quality.dataset}
            actionable={actionableOf(preview, quality)}
            fixReady={quality.fixReady}
            context={quality.context}
            effect={quality.effect}
            onShowRows={quality.onShowRows}
            onFix={quality.onFix}
        >
            {children}
        </QualityOverview>
    );
}

export function QueryChecks({
    preview,
    dataset,
}: { preview: LivePreview; dataset: string | null }) {
    return <QualityChecks shape={preview.counted} counting={preview.counting} dataset={dataset} />;
}
