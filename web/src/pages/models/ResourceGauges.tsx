import { IconChevronDown } from "@tabler/icons-react";
import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuRadioGroup,
    DropdownMenuRadioItem,
    DropdownMenuTrigger,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import type { FitInfo, TrainFitInfo } from "~/api/client";
import { SummarySection } from "~/components/CreateLayout";
import { PoolLink } from "~/components/PoolLink";
import { SummaryGauge } from "~/components/UsageGauge";
import { StatusText } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";
import type { DiskNeed } from "./BaseSummary";
import { type PoolFit, runnable } from "./runsHere";

const LOW_SPACE = 5 * 1024 ** 3;

function Figures({ title, children }: { title: string; children: ReactNode }) {
    return (
        <p className="tabular-nums">
            <span className="text-muted-foreground">{title}</span>
            {" · "}
            {children}
        </p>
    );
}

function Where({ children }: { children: ReactNode }) {
    return <p className="text-sm text-muted-foreground">{children}</p>;
}

type WeightsStore = {
    kind: "folder" | "s3";
    label: string;
    stagingFree: number | null | undefined;
};

const MAIN_POOL = "local";

function FolderPlace({ label }: { label: string }) {
    return (
        <>
            {`${label} in `}
            <PoolLink name={MAIN_POOL} />
        </>
    );
}

export function DiskGauge({
    need,
    free,
    total,
    onDisk,
    store,
}: {
    need: DiskNeed;
    free: number | null | undefined;
    total: number | null | undefined;
    onDisk: number | null;
    store: WeightsStore;
}) {
    const size = need?.size ?? onDisk;
    const title = need ? "To download" : "This model";
    const amount = size === null ? "size unknown" : bytes(size);
    if (store.kind === "s3") {
        const staging =
            store.stagingFree === null || store.stagingFree === undefined
                ? null
                : `${bytes(store.stagingFree)} free on the coordinator's disk to pass through`;
        return (
            <>
                <Figures title={title}>{[amount, staging].filter(Boolean).join(" · ")}</Figures>
                <Where>{`${store.label}: S3 reports no free space, so the bucket's quota is the limit.`}</Where>
            </>
        );
    }
    if (free === null || free === undefined || !total) {
        return (
            <>
                <Figures title={title}>{`${amount} · free space unknown`}</Figures>
                <Where>
                    <FolderPlace label={store.label} />
                </Where>
            </>
        );
    }
    const download = need?.size ?? 0;
    const here = need ? 0 : (onDisk ?? 0);
    const others = Math.max(0, total - free - here);
    return (
        <SummaryGauge
            label="Storage for model files"
            title={title}
            value={`${amount} · ${bytes(free)} free`}
            capacity={total}
            low={free - download < LOW_SPACE}
            segments={[
                {
                    key: "other",
                    kind: "other",
                    label: "Other files on the disk",
                    bytes: others,
                },
                {
                    key: "model",
                    kind: "weights",
                    label: need ? "This model's download" : "This model",
                    bytes: download || here,
                    planned: Boolean(need),
                },
            ]}
        >
            <span>
                <FolderPlace label={store.label} />
            </span>
        </SummaryGauge>
    );
}

type Verdict = { text: string; tone: "success" | "warning" | "destructive" | "muted" };

function verdict(fit: FitInfo | null, trainFit: TrainFitInfo | null, servesOnly: boolean): Verdict {
    if (!fit || !fit.available_bytes || fit.level === "unknown") {
        return { text: "Not checked", tone: "muted" };
    }
    if (!runnable(fit.level)) {
        return { text: "Too small", tone: "destructive" };
    }
    if (servesOnly) {
        return { text: "Runs", tone: fit.level === "limited" ? "warning" : "success" };
    }
    if (trainFit?.level === "fits") {
        return { text: "Runs and trains", tone: "success" };
    }
    return { text: "Runs only", tone: "warning" };
}

function memoryText(
    needed: number,
    available: number,
    short: boolean,
    perGpu: boolean,
    gpus: number,
): string {
    if (gpus > 1) {
        return short
            ? `Needs ${bytes(needed)} on each of ${gpus} GPUs · each has ${bytes(available)}`
            : `${bytes(needed)} of ${bytes(available)} on each of ${gpus} GPUs`;
    }
    if (perGpu) {
        return short
            ? `Needs ${bytes(needed)} on one GPU · the largest has ${bytes(available)}`
            : `${bytes(needed)} of ${bytes(available)} on one GPU`;
    }
    return short
        ? `Needs ${bytes(needed)} · has ${bytes(available)}`
        : `${bytes(needed)} of ${bytes(available)} memory`;
}

function PoolMemory({ pool, servesOnly }: { pool: PoolFit; servesOnly: boolean }) {
    const { fit } = pool;
    const result = verdict(fit, pool.trainFit, servesOnly);
    const available = fit?.available_bytes ?? 0;
    const gpus = fit?.gpus ?? 1;
    const needed = (gpus > 1 ? fit?.each_bytes : null) ?? fit?.needed_bytes ?? 0;
    const short = needed > available;
    return (
        <div className="flex flex-col gap-1.5">
            {result.tone === "muted" ? (
                <span className="text-muted-foreground">{result.text}</span>
            ) : (
                <StatusText tone={result.tone}>{result.text}</StatusText>
            )}
            {available > 0 && (
                <SummaryGauge
                    label={`Memory in pool ${pool.name}`}
                    title="This model"
                    value={memoryText(needed, available, short, Boolean(fit?.per_gpu), gpus)}
                    capacity={available}
                    low={fit?.level === "limited"}
                    segments={[
                        {
                            key: "needs",
                            kind: "weights",
                            label: "This model",
                            bytes: needed,
                            planned: true,
                        },
                    ]}
                />
            )}
        </div>
    );
}

const RANK: Record<Verdict["tone"], number> = { success: 0, warning: 1, muted: 2, destructive: 3 };

function bestPool(pools: PoolFit[], servesOnly: boolean): string {
    const ranked = [...pools].sort(
        (a, b) =>
            RANK[verdict(a.fit, a.trainFit, servesOnly).tone] -
            RANK[verdict(b.fit, b.trainFit, servesOnly).tone],
    );
    return ranked[0]?.name ?? "";
}

function PoolPicker({
    pools,
    value,
    servesOnly,
    onChange,
}: {
    pools: PoolFit[];
    value: string;
    servesOnly: boolean;
    onChange: (name: string) => void;
}) {
    if (pools.length < 2) {
        return pools[0] ? (
            <span className="text-sm text-muted-foreground">
                {"in "}
                <PoolLink name={pools[0].name} />
            </span>
        ) : null;
    }
    return (
        <span className="text-sm text-muted-foreground">
            {"in "}
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <button
                        type="button"
                        aria-label={`Pool: ${value}`}
                        className="inline-flex items-center gap-0.5 rounded-sm text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background"
                    >
                        {value}
                        <IconChevronDown aria-hidden="true" className="size-3.5" />
                    </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                    <DropdownMenuRadioGroup
                        value={value}
                        onValueChange={(next) => onChange(String(next))}
                    >
                        {pools.map((pool) => (
                            <DropdownMenuRadioItem key={pool.name} value={pool.name}>
                                <span className="flex flex-col">
                                    {pool.name}
                                    <span className="text-sm text-muted-foreground">
                                        {verdict(pool.fit, pool.trainFit, servesOnly).text}
                                    </span>
                                </span>
                            </DropdownMenuRadioItem>
                        ))}
                    </DropdownMenuRadioGroup>
                </DropdownMenuContent>
            </DropdownMenu>
        </span>
    );
}

export function MemorySection({ pools, servesOnly }: { pools: PoolFit[]; servesOnly: boolean }) {
    const [picked, setPicked] = useState<string | null>(null);
    const chosen =
        pools.find((pool) => pool.name === picked) ??
        pools.find((pool) => pool.name === bestPool(pools, servesOnly));
    return (
        <SummarySection
            title="Memory"
            action={
                <PoolPicker
                    pools={pools}
                    value={chosen?.name ?? ""}
                    servesOnly={servesOnly}
                    onChange={setPicked}
                />
            }
        >
            {chosen ? (
                <PoolMemory pool={chosen} servesOnly={servesOnly} />
            ) : (
                <span className="text-muted-foreground">Unknown</span>
            )}
        </SummarySection>
    );
}
