import type { ColumnDef } from "@tanstack/react-table";
import { DataGrid } from "obp-ui";
import { money } from "~/lib/cost";
import { milliseconds, percent } from "~/lib/format";
import { gpuTime } from "~/lib/traffic";

type HeadlineSideRow = {
    name: string;
    score: number;
    per_1m: number | null;
    currency: string | null;
    device_seconds_per_1m: number | null;
    device?: string | null;
    latency_p50_ms: number | null;
    latency_p95_ms: number | null;
};

type Row = HeadlineSideRow & { role: string };

function costOf(side: Row): string {
    if (side.per_1m !== null && side.currency) {
        const price = money(side.per_1m, side.currency);
        return side.role === "Reference" ? `${price} list price` : price;
    }
    if (side.device_seconds_per_1m !== null) {
        return gpuTime(side.device_seconds_per_1m, side.device);
    }
    return "–";
}

const COLUMNS: ColumnDef<Row, unknown>[] = [
    {
        id: "name",
        header: "Compared",
        meta: {
            description:
                "This version, the live one, the untrained baseline and the best reference model.",
        },
        cell: ({ row }) => (
            <span className="flex items-baseline gap-2">
                <span className="font-medium">{row.original.name}</span>
                <span className="text-sm text-muted-foreground">{row.original.role}</span>
            </span>
        ),
    },
    {
        id: "score",
        header: "Score",
        meta: { description: "The main metric on the same held-out rows and test examples." },
        cell: ({ row }) => <span className="tabular-nums">{percent(row.original.score)}</span>,
    },
    {
        id: "cost",
        header: "Cost / 1M tokens",
        meta: {
            description:
                "Measured GPU time per 1M tokens, priced when an admin prices the pool; list price for a reference.",
        },
        cell: ({ row }) => <span className="tabular-nums">{costOf(row.original)}</span>,
    },
    {
        id: "p50",
        header: "p50",
        meta: { description: "Median time to answer one row while it was scored." },
        cell: ({ row }) => (
            <span className="tabular-nums">{milliseconds(row.original.latency_p50_ms)}</span>
        ),
    },
    {
        id: "p95",
        header: "p95",
        meta: { description: "Time within which 95% of its answers came while it was scored." },
        cell: ({ row }) => (
            <span className="tabular-nums">{milliseconds(row.original.latency_p95_ms)}</span>
        ),
    },
];

export function HeadlineTable({
    version,
    live,
    baseline,
    reference,
}: {
    version: HeadlineSideRow;
    live: HeadlineSideRow | null | undefined;
    baseline: HeadlineSideRow | null | undefined;
    reference: HeadlineSideRow | null | undefined;
}) {
    const rows: Row[] = [
        { ...version, role: "This version" },
        ...(live ? [{ ...live, role: "Live" }] : []),
        ...(baseline && baseline.name !== live?.name
            ? [{ ...baseline, role: "Untrained baseline" }]
            : []),
        ...(reference ? [{ ...reference, role: "Reference" }] : []),
    ];
    return (
        <DataGrid
            columns={COLUMNS}
            rows={rows}
            getRowId={(row) => `${row.role}:${row.name}`}
            sortable={false}
            resizable={false}
        />
    );
}
