import type { ReactNode } from "react";
import { useMachineMetrics } from "~/api/machineQueries";
import type { components } from "~/api/schema";
import { Facts } from "~/components/Facts";
import { ErrorLine } from "~/components/Section";
import {
    ChartLegend,
    type ChartRow,
    type ChartSeries,
    TimeChart,
} from "~/components/charts/TimeChart";
import { axisBytes, axisShare, byteUnit } from "~/components/charts/axis";
import { bytes, relativeTime } from "~/lib/time";
import type { MachineRow } from "./machines";

type MetricsPoint = components["schemas"]["MetricsPoint"];
type NodeMetrics = components["schemas"]["NodeMetrics"];

const MAX_POINTS = 60;
const MINUTE = 60_000;
const UNIFIED = ["mps", "cpu"];

const LOAD: ChartSeries[] = [
    { key: "cpu", label: "CPU", color: "var(--chart-series-1)" },
    { key: "gpu", label: "GPU", color: "var(--chart-series-2)" },
];

function perMinute(points: MetricsPoint[]): MetricsPoint[] {
    const buckets = new Map<number, MetricsPoint>();
    for (const point of points) {
        buckets.set(Math.floor(Date.parse(point.at) / MINUTE), point);
    }
    return [...buckets.values()].slice(-MAX_POINTS);
}

function percentText(value: number): string {
    return `${Math.round(value)}%`;
}

function shareText(value: number): string {
    return percentText(value * 100);
}

function known(value: number | null | undefined): value is number {
    return value !== null && value !== undefined;
}

function share(value: number | null | undefined): number | null {
    return known(value) ? value / 100 : null;
}

function peakOf(rows: ChartRow[], key: string): number | null {
    const values = rows.map((row) => row[key]).filter(known);
    return values.length > 0 ? Math.max(...values) : null;
}

function present(rows: ChartRow[], series: ChartSeries[]): ChartSeries[] {
    return series.filter((item) => rows.some((row) => known(row[item.key])));
}

function Readout({ items }: { items: (string | null)[] }) {
    const shown = items.filter((item): item is string => item !== null);
    return shown.length > 0 ? (
        <span className="text-sm text-muted-foreground tabular-nums">{shown.join(" · ")}</span>
    ) : null;
}

function ChartPanel({
    title,
    now,
    peak,
    rows,
    series,
    children,
}: {
    title: string;
    now: ReactNode;
    peak: (string | null)[];
    rows: ChartRow[];
    series: ChartSeries[];
    children: ReactNode;
}) {
    return (
        <section className="flex min-w-0 flex-col gap-2">
            <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <span className="font-medium">{title}</span>
                <span className="tabular-nums">{now}</span>
            </div>
            <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-1">
                <ChartLegend series={series} />
                <Readout items={peak} />
            </div>
            {rows.length > 1 && series.length > 0 ? (
                children
            ) : (
                <p className="text-sm text-muted-foreground">
                    The chart fills in over the next few minutes.
                </p>
            )}
        </section>
    );
}

function loadRows(history: MetricsPoint[]): ChartRow[] {
    return history.map((point) => ({
        at: Date.parse(point.at),
        cpu: share(point.cpu_percent),
        gpu: share(point.gpu_percent),
    }));
}

function memoryRows(history: MetricsPoint[]): ChartRow[] {
    return history.map((point) => ({
        at: Date.parse(point.at),
        memory: point.memory_used_bytes ?? null,
        ram: point.ram_used_bytes ?? null,
    }));
}

function memorySeries(unified: boolean): ChartSeries[] {
    return unified
        ? [
              {
                  key: "memory",
                  label: "Memory, shared by CPU and GPU",
                  color: "var(--chart-series-1)",
              },
          ]
        : [
              { key: "memory", label: "GPU memory", color: "var(--chart-series-2)" },
              { key: "ram", label: "RAM", color: "var(--chart-series-1)" },
          ];
}

function nowText(parts: [string, string | null][]): string {
    const shown = parts.filter((part): part is [string, string] => part[1] !== null);
    return shown.length > 0
        ? shown.map(([name, value]) => `${name} ${value}`).join(" · ")
        : "Not reported";
}

function LoadChart({ history, current }: { history: MetricsPoint[]; current: NodeMetrics }) {
    const rows = loadRows(history);
    const series = present(rows, LOAD);
    const cpu = peakOf(rows, "cpu");
    const gpu = peakOf(rows, "gpu");
    return (
        <ChartPanel
            title="CPU and GPU busy"
            now={nowText([
                ["CPU", known(current.cpu_percent) ? percentText(current.cpu_percent) : null],
                ["GPU", known(current.gpu_percent) ? percentText(current.gpu_percent) : null],
            ])}
            peak={[
                cpu !== null ? `Peak CPU ${shareText(cpu)}` : null,
                gpu !== null ? `GPU ${shareText(gpu)}` : null,
            ]}
            rows={rows}
            series={series}
        >
            <TimeChart
                kind="lines"
                rows={rows}
                series={series}
                format={shareText}
                axisFormat={axisShare}
                bucketMs={MINUTE}
                label="CPU and GPU busy over the last hour"
                fractions
            />
        </ChartPanel>
    );
}

function MemoryChart({
    history,
    current,
    unified,
}: {
    history: MetricsPoint[];
    current: NodeMetrics;
    unified: boolean;
}) {
    const rows = memoryRows(history);
    const series = present(rows, memorySeries(unified));
    const total = current.memory_total_bytes;
    const peak = peakOf(rows, "memory");
    const used = current.memory_used_bytes;
    return (
        <ChartPanel
            title={unified ? "Memory in use" : "GPU memory and RAM in use"}
            now={known(used) && total ? `${bytes(used)} of ${bytes(total)}` : "Not reported"}
            peak={[peak !== null ? `Peak ${bytes(peak)}` : null]}
            rows={rows}
            series={series}
        >
            <TimeChart
                kind="lines"
                rows={rows}
                series={series}
                format={(value) => bytes(value)}
                axisFormat={axisBytes}
                axisUnit={byteUnit}
                bucketMs={MINUTE}
                label="Memory in use over the last hour"
            />
        </ChartPanel>
    );
}

function gpuText(gpu: NodeMetrics["gpus"][number]): string {
    const memory =
        known(gpu.memory_used_bytes) && gpu.memory_total_bytes
            ? `${bytes(gpu.memory_used_bytes)} of ${bytes(gpu.memory_total_bytes)}`
            : null;
    const busy = known(gpu.utilization) ? `${percentText(gpu.utilization)} busy` : null;
    return [memory, busy].filter(Boolean).join(" · ") || "Not reported";
}

function liveFacts(current: NodeMetrics): [string, ReactNode][] {
    const gpus: [string, ReactNode][] =
        current.gpus.length > 1
            ? current.gpus.map((gpu) => [
                  `GPU ${gpu.index}`,
                  <span key={String(gpu.index)} className="tabular-nums">
                      {gpuText(gpu)}
                  </span>,
              ])
            : [];
    return [...gpus, ["Sampled", relativeTime(current.at)]];
}

export function LiveMetrics({ row }: { row: MachineRow }) {
    const { node, pool } = row;
    const metrics = useMachineMetrics(pool.name, node.host, node.online);
    if (!node.online) {
        return <p className="text-muted-foreground">No live metrics while offline.</p>;
    }
    const current = metrics.data?.current ?? node.metrics;
    if (!current) {
        return (
            <>
                <ErrorLine error={metrics.error} />
                <p className="text-muted-foreground">
                    This machine has not reported live metrics. Workers and engines of this version
                    send them with each heartbeat.
                </p>
            </>
        );
    }
    const history = perMinute(metrics.data?.history ?? []);
    const unified = UNIFIED.includes(node.accelerator);
    return (
        <div className="flex min-w-0 flex-col gap-6">
            <ErrorLine error={metrics.error} />
            <LoadChart history={history} current={current} />
            <MemoryChart history={history} current={current} unified={unified} />
            <Facts items={liveFacts(current)} />
        </div>
    );
}
