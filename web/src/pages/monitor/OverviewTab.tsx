import { useRouter } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Busy,
    Card,
    CardContent,
    CardHeader,
    CheckboxSelect,
    ClearFilters,
    DataGrid,
} from "obp-ui";
import { Suspense, lazy, useEffect, useMemo, useRef } from "react";
import {
    type OverviewFilter,
    type OverviewModel,
    type RequestOverview,
    overviewFilter,
    useRequestFacets,
    useRequestOverview,
    useRequestSummary,
} from "~/api/requestQueries";
import { ModelName, withDeleted } from "~/components/ModelName";
import { modelOption } from "~/components/PublisherLogo";
import { ErrorLine, Section } from "~/components/Section";
import { SkeletonBar, SkeletonChart } from "~/components/Skeletons";
import type { ChartSeries } from "~/components/charts/TimeChart";
import { CHART_HEIGHT } from "~/components/charts/size";
import { count, milliseconds, percent } from "~/lib/format";
import { listHref, splitList, useListSearch } from "~/lib/listSearch";
import {
    DEFAULT_RANGE,
    OVERVIEW_KEYS,
    OVERVIEW_PATH,
    REQUESTS_PATH,
    clockTime,
    rangeOf,
} from "~/lib/requests";
import { exactTime, relativeTime, timeValue } from "~/lib/time";
import { NothingYet, RangeSelect, SummaryStrip } from "./RequestsTab";

const SLOT_COLORS = [
    "var(--primary)",
    "var(--file-sql)",
    "var(--file-parquet)",
    "var(--file-tsv)",
    "var(--file-json)",
];
const OTHER_COLOR = "var(--neutral)";
const SEPARATOR = "\u0000";
const Charts = lazy(() => import("./OverviewCharts"));

function assignSlots(keys: string[], kept: Map<string, number>): Map<string, number> {
    const next = new Map<string, number>();
    for (const key of keys) {
        const slot = kept.get(key);
        if (slot !== undefined && ![...next.values()].includes(slot)) {
            next.set(key, slot);
        }
    }
    const taken = new Set(next.values());
    const free = SLOT_COLORS.map((_, index) => index).filter((index) => !taken.has(index));
    for (const key of keys) {
        if (!next.has(key)) {
            next.set(key, free.shift() ?? 0);
        }
    }
    return next;
}

function useStableSlots(keys: string[]): Map<string, number> {
    const kept = useRef(new Map<string, number>());
    const signature = keys.join(SEPARATOR);
    const slots = useMemo(
        () => assignSlots(signature ? signature.split(SEPARATOR) : [], kept.current),
        [signature],
    );
    useEffect(() => {
        kept.current = slots;
    }, [slots]);
    return slots;
}

function chartSeries(overview: RequestOverview | undefined, slots: Map<string, number>) {
    return (overview?.series ?? []).map(
        (item): ChartSeries => ({
            key: item.key,
            label: withDeleted(item.label, item.deleted),
            color: item.other ? OTHER_COLOR : SLOT_COLORS[slots.get(item.key) ?? 0],
        }),
    );
}

const COLUMNS: ColumnDef<OverviewModel, unknown>[] = [
    {
        id: "model",
        header: "Model",
        meta: {
            description: "A model that answered in the range; it opens that model's requests.",
        },
        enableHiding: false,
        accessorFn: (row) => row.label.toLowerCase(),
        cell: ({ row }) => (
            <span className="block max-w-72 truncate" title={row.original.key}>
                <ModelName name={row.original.label} deleted={row.original.deleted} />
            </span>
        ),
    },
    {
        id: "requests",
        header: "Requests",
        meta: { description: "Calls to the model on the /v1 API in the range." },
        accessorFn: (row) => row.requests,
        cell: ({ row }) => <span className="tabular-nums">{count(row.original.requests)}</span>,
    },
    {
        id: "errors",
        header: "Error rate",
        meta: { description: "The share of its requests that ended in a 4xx or 5xx." },
        accessorFn: (row) => row.error_rate ?? undefined,
        sortUndefined: "last",
        cell: ({ row }) => <span className="tabular-nums">{percent(row.original.error_rate)}</span>,
    },
    {
        id: "p50",
        header: "Latency p50",
        meta: { description: "Median time to answer its requests, as measured by the gateway." },
        accessorFn: (row) => row.p50_ms ?? undefined,
        sortUndefined: "last",
        cell: ({ row }) => (
            <span className="tabular-nums">{milliseconds(row.original.p50_ms)}</span>
        ),
    },
    {
        id: "p95",
        header: "Latency p95",
        meta: {
            description:
                "Time within which 95% of its requests were answered, as measured by the gateway.",
        },
        accessorFn: (row) => row.p95_ms ?? undefined,
        sortUndefined: "last",
        cell: ({ row }) => (
            <span className="tabular-nums">{milliseconds(row.original.p95_ms)}</span>
        ),
    },
    {
        id: "tokens",
        header: "Tokens in / out",
        meta: { description: "Prompt tokens read and completion tokens written over the range." },
        accessorFn: (row) => row.prompt_tokens + row.completion_tokens,
        cell: ({ row }) => (
            <span className="tabular-nums">
                {`${count(row.original.prompt_tokens)} / ${count(row.original.completion_tokens)}`}
            </span>
        ),
    },
    {
        id: "last",
        header: "Last request",
        meta: { description: "When the model last answered a call." },
        accessorFn: (row) => timeValue(row.last_at),
        sortUndefined: "last",
        cell: ({ row }) =>
            row.original.last_at ? (
                <time
                    dateTime={row.original.last_at}
                    title={exactTime(row.original.last_at)}
                    className="whitespace-nowrap tabular-nums"
                >
                    {`${clockTime(row.original.last_at)}, ${relativeTime(row.original.last_at)}`}
                </time>
            ) : (
                <span className="text-muted-foreground">–</span>
            ),
    },
];

const CHARTS = ["requests", "errors", "latency", "tokens"];

function ChartsLoading() {
    return (
        <Busy label="Loading charts" className="grid grid-cols-1 gap-panel-gap xl:grid-cols-2">
            {CHARTS.map((key) => (
                <Card key={key}>
                    <CardHeader>
                        <SkeletonBar className="w-44" />
                        <SkeletonBar small className="w-72" />
                    </CardHeader>
                    <CardContent>
                        <SkeletonChart height={CHART_HEIGHT} />
                    </CardContent>
                </Card>
            ))}
        </Busy>
    );
}

export function OverviewTab({ paused }: { paused: boolean }) {
    const router = useRouter();
    const { search, update } = useListSearch(OVERVIEW_PATH, OVERVIEW_KEYS);
    const range = rangeOf(search.range ?? DEFAULT_RANGE).value;
    const filter: OverviewFilter = useMemo(
        () => ({ model: splitList(search.model), range }),
        [search.model, range],
    );
    const overview = useRequestOverview(filter, paused);
    const summary = useRequestSummary(overviewFilter(filter), paused);
    const facets = useRequestFacets(overviewFilter({ ...filter, model: [] }), paused);
    const slots = useStableSlots(
        (overview.data?.series ?? []).filter((item) => !item.other).map((item) => item.key),
    );
    const series = chartSeries(overview.data, slots);
    const options = facets.data?.models ?? [];
    const known = new Set(options.map((option) => option.value));
    const models = [
        ...options,
        ...filter.model
            .filter((value) => !known.has(value))
            .map((value) => ({ value, label: value, count: 0 })),
    ];
    const data = overview.data;
    const nothing = data !== undefined && data.models.length === 0;
    const empty =
        filter.model.length > 0 ? (
            <p className="text-muted-foreground">No requests from these models.</p>
        ) : summary.data ? (
            <NothingYet summary={summary.data} range={range} />
        ) : (
            <p className="text-muted-foreground">No requests.</p>
        );
    return (
        <>
            <div className="flex flex-wrap items-center gap-2">
                <CheckboxSelect
                    label="Model"
                    allLabel="All models"
                    noun="models"
                    options={models.map(modelOption)}
                    value={filter.model}
                    onValueChange={(next) => update({ model: next.join(",") })}
                />
                <RangeSelect
                    range={range}
                    onRange={(next) => update({ range: next === DEFAULT_RANGE ? "" : next })}
                />
                <ClearFilters
                    shown={filter.model.length > 0}
                    onClear={() => update({ model: "" })}
                />
            </div>
            <SummaryStrip
                summary={summary.data}
                loading={summary.isLoading && summary.failureCount === 0}
                note={nothing ? empty : undefined}
            />
            <ErrorLine error={overview.error ?? summary.error} />
            {nothing ? null : data ? (
                <Suspense fallback={<ChartsLoading />}>
                    <Charts overview={data} series={series} dimmed={overview.isPlaceholderData} />
                </Suspense>
            ) : overview.isLoading ? (
                <ChartsLoading />
            ) : null}
            {!nothing && (data || overview.isLoading) && (
                <Section
                    title="Models"
                    caption={`Every model that answered ${rangeOf(range).phrase}. A row opens its requests.`}
                    flush
                >
                    <DataGrid
                        columns={COLUMNS}
                        rows={data?.models ?? []}
                        getRowId={(row) => row.key}
                        loading={overview.isLoading}
                        loadingLabel="Loading models"
                        storageKey="minibrain.overview.columns"
                        initialSort={[{ id: "requests", desc: true }]}
                        onOpen={(row) =>
                            router.history.push(
                                listHref(REQUESTS_PATH, {
                                    model: row.key,
                                    range: range === DEFAULT_RANGE ? undefined : range,
                                }),
                            )
                        }
                        rowLabel={(row) =>
                            `${withDeleted(row.label, row.deleted)}, ${count(row.requests)} requests`
                        }
                        minWidth="min-w-[860px]"
                    />
                </Section>
            )}
        </>
    );
}
