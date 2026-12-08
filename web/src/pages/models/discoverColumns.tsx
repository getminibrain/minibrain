import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    DataGrid,
    DataGridDetail,
    Link,
    SearchInput,
    Skeleton,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import type { ReactNode } from "react";
import type { CatalogEntry } from "~/api/client";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { SkeletonBar } from "~/components/Skeletons";
import { StatusText, percentOf } from "~/components/models/StatusText";
import { modelPageHref } from "~/lib/modelLinks";
import type { ModelsSearch } from "~/lib/modelsSearch";
import { bytes, timeValue } from "~/lib/time";
import { licenceUseLabel } from "./DiscoverFilters";
import { FormatHelp, schemes } from "./formats";
import { TRAIN_MEMORY_INFO, leastTrainMemory, trainText } from "./runsHere";

function leastMemory(entry: CatalogEntry): number {
    return Math.min(...entry.variants.map((variant) => variant.fit.needed_bytes));
}

export function memoryNeeded(entry: CatalogEntry): string {
    const needs = new Set(entry.variants.map((variant) => variant.fit.needed_bytes));
    const least = bytes(leastMemory(entry));
    return needs.size > 1 ? `From ${least}` : least;
}

export function AddedStatus({ added }: { added: CatalogEntry["added"] }) {
    const states = added.map((item) => item.availability);
    const moving = states.find((state) => ["downloading", "importing"].includes(state.state));
    if (moving) {
        const progress = moving.progress;
        return (
            <StatusText
                tone="info"
                active
                progress={percentOf(progress)}
                className="text-sm tabular-nums"
            >
                {moving.state === "importing" ? "Importing" : "Downloading"}
                {progress !== null && progress !== undefined
                    ? ` · ${Math.round(progress * 100)}%`
                    : "…"}
            </StatusText>
        );
    }
    const available = added.find((item) => item.availability.state === "available");
    if (available) {
        return (
            <Link href={modelPageHref(available.key)} className="w-fit hover:underline">
                <StatusText tone="success" className="text-sm">
                    On this install
                </StatusText>
            </Link>
        );
    }
    if (states.some((state) => state.state === "not_downloaded")) {
        return (
            <StatusText tone="destructive" className="text-sm">
                Download failed
            </StatusText>
        );
    }
    return null;
}

function smallestVariant(entry: CatalogEntry): number {
    return Math.min(...entry.variants.map((variant) => variant.size_bytes));
}

const DOWNLOADS = new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
});

const RELEASED = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric" });

export const CONTEXT_INFO = "The longest prompt plus answer the model takes, in tokens.";

export function contextText(entry: CatalogEntry): string | null {
    return entry.context_tokens ? `${Math.round(entry.context_tokens / 1024)}K` : null;
}

export function releasedText(entry: CatalogEntry): string | null {
    return entry.released ? RELEASED.format(new Date(`${entry.released}T00:00:00`)) : null;
}

export function parameters(entry: CatalogEntry): string {
    return `${entry.params_b.toFixed(1)}B${entry.moe ? " MoE" : ""}`;
}

const muted = (text: string) => <span className="text-muted-foreground">{text}</span>;

function trainHint(entry: CatalogEntry, pool: string): ReactNode {
    const levels = new Set(entry.variants.map((variant) => variant.train_fit.level));
    if (levels.has("fits")) {
        return (
            <StatusText tone="success">
                {"Trains on "}
                <PoolLink name={pool} />
            </StatusText>
        );
    }
    if (levels.has("insufficient")) {
        return (
            <StatusText tone="neutral">
                {"Too large to train on "}
                <PoolLink name={pool} />
            </StatusText>
        );
    }
    return null;
}

function runHint(entry: CatalogEntry, pool: string): ReactNode {
    const fits = entry.variants.map((variant) => variant.fit);
    if (!fits.every((fit) => fit.level === "insufficient")) {
        return null;
    }
    return (
        <StatusText tone="neutral">
            {fits.some((fit) => fit.per_gpu) ? "Larger than any one GPU on " : "Too large for "}
            <PoolLink name={pool} />
        </StatusText>
    );
}

function MemoryCell({ entry, pool }: { entry: CatalogEntry; pool: string }) {
    const train = leastTrainMemory(entry);
    const hint = runHint(entry, pool) ?? trainHint(entry, pool);
    return (
        <span className="flex flex-col tabular-nums">
            <span>{`${memoryNeeded(entry)} to run`}</span>
            <DataGridDetail className="text-sm text-muted-foreground">
                {train === null ? "Serve only" : `${bytes(train.bytes)} to train (${train.method})`}
            </DataGridDetail>
            {hint && (
                <DataGridDetail className="text-sm text-muted-foreground">{hint}</DataGridDetail>
            )}
        </span>
    );
}

function TrainMemory({ entry, pool }: { entry: CatalogEntry; pool: string }) {
    const least = leastTrainMemory(entry);
    if (least === null) {
        return muted("Serve only");
    }
    const hint = trainHint(entry, pool);
    return (
        <span className="flex flex-col">
            <span>{trainText(least)}</span>
            {hint && (
                <DataGridDetail className="text-sm text-muted-foreground">{hint}</DataGridDetail>
            )}
        </span>
    );
}

export const COLUMNS_KEY = "minibrain.discover.columns.v6";

export const HIDDEN_COLUMNS = [
    "formats",
    "train",
    "newer",
    "publisher",
    "tasks",
    "downloads",
    "architecture",
    "generation",
    "repo",
];

export function columns(
    names: Map<string, string>,
    pool: string,
): ColumnDef<CatalogEntry, unknown>[] {
    return [
        {
            id: "model",
            header: "Model",
            meta: {
                description:
                    "The model as its publisher names it, its formats, and whether it is already on this install.",
            },
            enableHiding: false,
            accessorFn: (entry) => entry.name.toLowerCase(),
            cell: ({ row }) => (
                <div className="flex w-full min-w-60 items-center gap-3">
                    <PublisherLogo publisher={row.original.provider} name={row.original.name} />
                    <div className="flex min-w-0 flex-col">
                        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                            <span className="min-w-0 truncate text-base font-semibold">
                                {row.original.name}
                            </span>
                            {row.original.recommended && (
                                <Badge variant="outline">Recommended</Badge>
                            )}
                        </span>
                        <span className="truncate text-sm text-muted-foreground">
                            {schemes(row.original).join(" · ")}
                        </span>
                        <AddedStatus added={row.original.added} />
                        <DataGridDetail
                            className="line-clamp-2 whitespace-normal text-sm text-muted-foreground"
                            title={row.original.description}
                        >
                            {row.original.description}
                        </DataGridDetail>
                    </div>
                </div>
            ),
        },
        {
            id: "newer",
            header: "Newer version",
            meta: {
                description:
                    "The model from a later generation that replaces this one, if there is one.",
            },
            accessorFn: (entry) =>
                entry.superseded_by
                    ? (names.get(entry.superseded_by) ?? entry.superseded_by).toLowerCase()
                    : undefined,
            sortUndefined: "last",
            cell: ({ row }) =>
                row.original.superseded_by
                    ? (names.get(row.original.superseded_by) ?? row.original.superseded_by)
                    : muted("—"),
        },
        {
            id: "publisher",
            header: "Publisher",
            meta: { description: "The company or lab that publishes the weights." },
            accessorFn: (entry) => entry.provider,
        },
        {
            id: "parameters",
            header: "Parameters",
            meta: {
                description: "Number of weights, in billions; MoE marks a mixture of experts.",
            },
            accessorFn: (entry) => entry.params_b,
            cell: ({ row }) => parameters(row.original),
        },
        {
            id: "context",
            header: "Context",
            meta: { description: CONTEXT_INFO },
            accessorFn: (entry) => entry.context_tokens ?? undefined,
            sortUndefined: "last",
            cell: ({ row }) => contextText(row.original) ?? muted("—"),
        },
        {
            id: "formats",
            header: "Formats",
            meta: {
                info: <FormatHelp />,
                description:
                    "The weight formats it comes in: full precision trains and serves, quantized only serves.",
            },
            accessorFn: (entry) => schemes(entry).join(" · "),
        },
        {
            id: "memory",
            header: "Memory",
            meta: {
                description:
                    "Memory to run, in the smallest format, and the least to train in the pool, with LoRA or QLoRA as labelled.",
            },
            accessorFn: leastMemory,
            cell: ({ row }) => <MemoryCell entry={row.original} pool={pool} />,
        },
        {
            id: "train",
            header: "To train",
            meta: { description: TRAIN_MEMORY_INFO },
            accessorFn: (entry) => leastTrainMemory(entry)?.bytes ?? Number.POSITIVE_INFINITY,
            cell: ({ row }) => <TrainMemory entry={row.original} pool={pool} />,
        },
        {
            id: "size",
            header: "Download",
            meta: {
                description:
                    "Size of the files to download, for the smallest format when there are several.",
            },
            accessorFn: smallestVariant,
            cell: ({ row }) =>
                row.original.variants.length > 1
                    ? `From ${bytes(smallestVariant(row.original))}`
                    : bytes(row.original.variants[0]?.size_bytes),
        },
        {
            id: "released",
            header: "Released",
            meta: { description: "When the publisher released the model." },
            accessorFn: (entry) => timeValue(entry.released),
            sortUndefined: "last",
            cell: ({ row }) => releasedText(row.original) ?? muted("—"),
        },
        {
            id: "licence",
            header: "Licence",
            meta: {
                description:
                    "The licence and whether it allows commercial use; hover a cell for a summary.",
            },
            accessorFn: (entry) => entry.license_name,
            cell: ({ row }) => (
                <Tooltip>
                    <TooltipTrigger asChild>
                        <span className="flex max-w-36 flex-col">
                            <span className="truncate">{row.original.license_name}</span>
                            <DataGridDetail className="truncate text-sm text-muted-foreground">
                                {`Commercial use: ${licenceUseLabel(row.original.license_use).toLowerCase()}`}
                            </DataGridDetail>
                        </span>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-72">
                        {row.original.license_summary}
                    </TooltipContent>
                </Tooltip>
            ),
        },
        {
            id: "tasks",
            header: "Tasks",
            meta: {
                description:
                    "What the model is suited to, such as chat, reasoning, tool calling or extraction.",
            },
            accessorFn: (entry) => entry.capabilities.join(", "),
        },
        {
            id: "downloads",
            header: "Downloads",
            meta: {
                description: "Downloads on Hugging Face, as counted when the catalogue was built.",
            },
            accessorFn: (entry) => entry.popularity,
            cell: ({ row }) => DOWNLOADS.format(row.original.popularity),
        },
        {
            id: "architecture",
            header: "Architecture",
            meta: {
                description:
                    "The model architecture as its config names it, such as qwen3 or gemma3_text.",
            },
            accessorFn: (entry) => entry.architecture,
        },
        {
            id: "generation",
            header: "Generation",
            meta: { description: "The release within the model's family, such as 3 for Qwen3." },
            accessorFn: (entry) => entry.generation,
        },
        {
            id: "repo",
            header: "Repository",
            meta: { description: "The Hugging Face repository the weights come from." },
            accessorFn: (entry) => entry.repo,
            cell: ({ row }) => <span className="font-mono">{row.original.repo}</span>,
        },
    ];
}

const SKELETON_GROUPS: { id: string; title?: string; rows: number }[] = [
    { id: "toggles", rows: 2 },
    { id: "task", title: "Task", rows: 5 },
    { id: "size", title: "Size", rows: 4 },
    { id: "format", title: "Format", rows: 2 },
    { id: "publisher", title: "Publisher", rows: 6 },
    { id: "commercial", title: "Commercial use", rows: 3 },
    { id: "licence", title: "Licence", rows: 3 },
    { id: "access", title: "Access", rows: 2 },
];

const SKELETON_WIDTHS = ["70%", "52%", "64%", "46%", "58%", "40%"];

function skeletonRows(id: string, rows: number): string[] {
    return SKELETON_WIDTHS.slice(0, rows).map((width) => `${id}:${width}`);
}

function FilterSkeleton() {
    return (
        <div className="flex flex-col divide-y rounded-md border bg-card">
            <div className="flex h-12 items-center px-4">
                <span className="font-semibold">Filters</span>
            </div>
            {SKELETON_GROUPS.map((group) => (
                <div key={group.id} className="flex flex-col px-4 py-4">
                    {group.title && <span className="mb-2 font-semibold">{group.title}</span>}
                    {skeletonRows(group.id, group.rows).map((row) => (
                        <div key={row} className="flex h-[26px] items-center gap-2">
                            <Skeleton className="size-4 rounded-sm" />
                            <Skeleton className="h-3.5" style={{ width: row.split(":")[1] }} />
                            <Skeleton className="ml-auto h-3.5 w-5" />
                        </div>
                    ))}
                </div>
            ))}
        </div>
    );
}

function noSelection() {}

export function DiscoverSkeleton({
    columns,
    search,
    update,
}: {
    columns: ColumnDef<CatalogEntry, unknown>[];
    search: ModelsSearch;
    update: (patch: ModelsSearch) => void;
}) {
    return (
        <div className="flex flex-col gap-3">
            <div className="flex items-start gap-4">
                <aside className="hidden w-60 shrink-0 min-[1400px]:block">
                    <FilterSkeleton />
                </aside>
                <div className="flex min-w-0 flex-1 flex-col gap-3">
                    <div className="flex flex-wrap items-center gap-2">
                        <SearchInput
                            aria-label="Search supported models"
                            placeholder="Search supported models"
                            value={search.q ?? ""}
                            onValueChange={(q) => update({ q })}
                            className="w-64"
                        />
                        <Skeleton className="h-8 w-28 min-[1400px]:hidden" />
                        <span className="flex w-32">
                            <SkeletonBar small className="w-20" />
                        </span>
                        <Skeleton className="ml-auto h-8 w-44" />
                    </div>
                    <DataGrid
                        columns={columns}
                        rows={[]}
                        loading
                        loadingRows="fill"
                        loadingLines={3}
                        loadingLabel="Loading models"
                        storageKey={COLUMNS_KEY}
                        columnPicker
                        hiddenColumns={HIDDEN_COLUMNS}
                        selectedIds={[]}
                        onSelectedIdsChange={noSelection}
                        minWidth="min-w-[840px]"
                    />
                </div>
            </div>
        </div>
    );
}
