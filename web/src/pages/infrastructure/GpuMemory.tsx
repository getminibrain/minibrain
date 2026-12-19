import { Badge, Link } from "obp-ui";
import type { components } from "~/api/schema";
import { type GaugeKind, type GaugeSegment, UsageGauge } from "~/components/UsageGauge";
import { jobHref, modelPageHref } from "~/lib/modelLinks";
import { relativeTime } from "~/lib/time";
import type { NodeInfo, PoolInfo } from "./parts";

type GpuUse = components["schemas"]["GpuUse"];
type GpuHolder = components["schemas"]["GpuHolder"];
type GpuClass = NonNullable<GpuHolder["gpu_class"]>;

const LINK = "text-primary hover:underline";
const GIB = 1024 ** 3;

function gb(value: number): string {
    return `${(value / GIB).toFixed(1)} GB`;
}

const CLASS_LABELS: Record<GpuClass, string> = {
    always_on: "Always on",
    fixed: "Fixed",
    on_demand: "On demand",
};

const CLASS_KINDS: Record<GpuClass, GaugeKind> = {
    always_on: "weights",
    fixed: "adapters",
    on_demand: "training",
};

function kindOf(holder: GpuHolder): string {
    return holder.gpu_class ? CLASS_LABELS[holder.gpu_class] : "Job";
}

function segments(gpu: GpuUse): GaugeSegment[] {
    return gpu.holders.map((holder, index) => ({
        key: `${holder.label}-${index}`,
        kind: holder.gpu_class ? CLASS_KINDS[holder.gpu_class] : "measured",
        label: holder.label,
        legend: kindOf(holder),
        bytes: holder.bytes,
        planned: holder.starting,
    }));
}

function HolderLine({ holder }: { holder: GpuHolder }) {
    const href =
        holder.kind === "job" && holder.job_id
            ? jobHref({ id: holder.job_id, kind: holder.job_kind ?? "" })
            : holder.model
              ? modelPageHref(holder.model)
              : null;
    return (
        <li className="flex min-w-0 items-baseline justify-between gap-3">
            <span className="flex min-w-0 items-baseline gap-2">
                {href ? (
                    <Link href={href} className={`truncate ${LINK}`}>
                        {holder.label}
                    </Link>
                ) : (
                    <span className="truncate">{holder.label}</span>
                )}
                <Badge variant="outline">{kindOf(holder)}</Badge>
                {holder.unloading && <span className="text-sm text-warning">Unloading</span>}
                {holder.starting && <span className="text-sm text-muted-foreground">Starting</span>}
            </span>
            <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                {gb(holder.bytes)}
            </span>
        </li>
    );
}

function GpuBar({ gpu, host }: { gpu: GpuUse; host: string }) {
    return (
        <div className="flex min-w-0 flex-col gap-2" data-testid={`gpu-${gpu.index}`}>
            <div className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{`GPU ${gpu.index}`}</span>
                <span className="text-sm text-muted-foreground tabular-nums">
                    {`${gpu.name} · ${gb(gpu.free_bytes)} free of ${gb(gpu.usable_bytes)}`}
                </span>
            </div>
            <UsageGauge
                label={`GPU ${gpu.index} of ${host}`}
                capacity={gpu.usable_bytes}
                segments={segments(gpu)}
                free={false}
                legend={false}
            />
            {gpu.holders.length > 0 ? (
                <ul className="flex flex-col gap-1">
                    {gpu.holders.map((holder, index) => (
                        <HolderLine key={`${holder.label}-${index}`} holder={holder} />
                    ))}
                </ul>
            ) : (
                <span className="text-sm text-muted-foreground">Idle</span>
            )}
        </div>
    );
}

export function GpuMemory({ node, pool }: { node: NodeInfo; pool: PoolInfo }) {
    const gpus = node.gpu_use ?? [];
    const waits = pool.waits ?? [];
    const decisions = (pool.decisions ?? []).filter(
        (item) => !item.host || item.host === node.host,
    );
    if (gpus.length === 0 && waits.length === 0 && decisions.length === 0) {
        return null;
    }
    return (
        <section aria-label="GPU memory" className="flex min-w-0 flex-col gap-4">
            <h3 className="text-base font-semibold">GPU memory</h3>
            {gpus.map((gpu) => (
                <GpuBar key={gpu.index} gpu={gpu} host={node.host} />
            ))}
            {waits.length > 0 && (
                <div className="flex flex-col gap-1">
                    <span className="text-sm text-muted-foreground">{`Waiting in pool ${pool.name}`}</span>
                    <ul className="flex flex-col gap-1">
                        {waits.map((wait) => (
                            <li key={`${wait.what}-${wait.reason}`} className="text-sm">
                                <span className="font-medium">{wait.what}</span>
                                {`: ${wait.reason}`}
                            </li>
                        ))}
                    </ul>
                </div>
            )}
            {decisions.length > 0 && (
                <div className="flex flex-col gap-1">
                    <span className="text-sm text-muted-foreground">Placement decisions</span>
                    <ul className="flex flex-col gap-1">
                        {decisions.map((item) => (
                            <li
                                key={`${item.at}-${item.text}`}
                                className="flex items-baseline justify-between gap-3 text-sm"
                            >
                                <span className="min-w-0">{item.text}</span>
                                <span className="shrink-0 text-muted-foreground tabular-nums">
                                    {relativeTime(item.at)}
                                </span>
                            </li>
                        ))}
                    </ul>
                </div>
            )}
        </section>
    );
}
