import {
    IconBooks,
    IconChevronRight,
    IconCpu,
    IconFiles,
    IconMessageQuestion,
    IconPlus,
    IconPuzzle,
    IconRefresh,
    IconStack2,
    type TablerIcon,
} from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { Badge, Button, Link, StatusDot, type StatusDotTone } from "obp-ui";
import type { ReactNode } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import { type IndexInfo, RETRIEVAL_HINTS, syncing } from "~/api/indexQueries";
import { ErrorLine, PanelSection } from "~/components/Section";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { ReadLink } from "~/pages/models/AddModelSummary";
import { type SourceKind, downloadsEmbedder, useIndexChange } from "./shared";

type Status = {
    tone: StatusDotTone;
    title: string;
    detail: ReactNode;
    active?: boolean;
    waiting?: boolean;
    progress?: number | null;
};

const KIND_WORDS: Record<SourceKind, [string, string]> = {
    files: ["upload", "uploads"],
    folder: ["folder", "folders"],
    bucket: ["bucket", "buckets"],
    table: ["table", "tables"],
};

function statusOf(index: IndexInfo): Status {
    const job = index.job;
    if (job?.status === "running") {
        return {
            tone: "info",
            title: "Syncing",
            detail: `${job.progress === null ? "" : `${Math.round(job.progress * 100)}% · `}Reading, splitting and embedding its sources on this install.`,
            active: job.progress === null,
            progress: job.progress === null ? null : job.progress * 100,
        };
    }
    if (index.waiting || job?.status === "queued") {
        return {
            tone: "info",
            title: "Sync queued",
            detail: index.waiting ?? "Waiting for a worker to take it.",
            waiting: true,
        };
    }
    if (index.sync_error) {
        return { tone: "destructive", title: "Last sync failed", detail: index.sync_error };
    }
    if (!index.synced_at) {
        return {
            tone: "muted",
            title: "Not synced yet",
            detail: index.sources.length
                ? "Sync to read its sources into the index."
                : "Add a source, then sync.",
        };
    }
    if (index.changed) {
        return {
            tone: "warning",
            title: "Out of date",
            detail: "Sources or settings changed since the last sync. Sync to apply them.",
        };
    }
    return {
        tone: "success",
        title: "Up to date",
        detail: (
            <span>
                Synced <When value={index.synced_at} />
            </span>
        ),
    };
}

function StatusLine({ index }: { index: IndexInfo }) {
    const status = statusOf(index);
    return (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b px-4 py-3">
            <StatusDot
                tone={status.tone}
                active={status.active}
                waiting={status.waiting}
                progress={status.progress ?? null}
            />
            <span className="font-medium">{status.title}</span>
            <span className="min-w-0 flex-1 text-sm text-muted-foreground">{status.detail}</span>
            {index.job && (
                <Link
                    href={jobPageHref(index.job.id)}
                    className="text-sm text-primary tabular-nums hover:underline"
                >
                    {`Job ${index.job.id}`}
                </Link>
            )}
        </div>
    );
}

function kindsLine(index: IndexInfo): string {
    if (index.sources.length === 0) {
        return "None yet";
    }
    const counts = new Map<SourceKind, number>();
    for (const source of index.sources) {
        counts.set(source.kind, (counts.get(source.kind) ?? 0) + 1);
    }
    return [...counts]
        .map(([kind, number]) => `${number} ${KIND_WORDS[kind][number === 1 ? 0 : 1]}`)
        .join(" · ");
}

function documentsLine(index: IndexInfo): ReactNode {
    if (index.problems.length > 0) {
        const unread = count(index.problems.length);
        return <span className="text-warning">{`${unread} could not be read`}</span>;
    }
    return index.synced_at ? "All of them read" : "Read at the first sync";
}

function chunksLine(index: IndexInfo): string {
    if (index.documents === 0) {
        return "Passages a few paragraphs long";
    }
    const each = Math.max(1, Math.round(index.chunks / index.documents));
    return `About ${count(each)} per document`;
}

function requestStage(index: IndexInfo): { value: string; detail: string } {
    if (index.retrieval === "off") {
        return { value: "Nothing", detail: "Retrieval is off" };
    }
    const detail = `Within ${count(index.context_tokens)} tokens`;
    return {
        value: `Top ${count(index.top_k)}`,
        detail: index.retrieval === "required" ? `${detail}, or no answer` : detail,
    };
}

function Stage({
    icon: Icon,
    label,
    value,
    detail,
    tip,
    first = false,
}: {
    icon: TablerIcon;
    label: string;
    value: ReactNode;
    detail: ReactNode;
    tip?: string;
    first?: boolean;
}) {
    return (
        <li className="relative flex min-w-0 flex-col gap-1 px-4 py-4" title={tip}>
            <span className="flex items-center gap-2 text-sm text-muted-foreground">
                <Icon aria-hidden="true" className="size-4 shrink-0" />
                {label}
            </span>
            <span className="text-xl font-semibold tabular-nums">{value}</span>
            <span className="truncate text-sm text-muted-foreground">{detail}</span>
            {!first && (
                <span
                    aria-hidden="true"
                    className="absolute top-1/2 -left-2.5 flex size-5 -translate-y-1/2 items-center justify-center rounded-full border bg-card text-muted-foreground"
                >
                    <IconChevronRight className="size-3" />
                </span>
            )}
        </li>
    );
}

function Pipeline({ index }: { index: IndexInfo }) {
    const request = requestStage(index);
    return (
        <ol aria-label="How the index fills" className="grid grid-cols-4 divide-x">
            <Stage
                first
                icon={IconStack2}
                label="Sources"
                value={count(index.sources.length)}
                detail={kindsLine(index)}
            />
            <Stage
                icon={IconFiles}
                label="Documents"
                value={count(index.documents)}
                detail={documentsLine(index)}
            />
            <Stage
                icon={IconPuzzle}
                label="Chunks"
                value={count(index.chunks)}
                detail={chunksLine(index)}
            />
            <Stage
                icon={IconMessageQuestion}
                label="Each request gets"
                value={request.value}
                detail={request.detail}
                tip={RETRIEVAL_HINTS[index.retrieval]}
            />
        </ol>
    );
}

const EMBEDDER_STATES = { ready: "", pending: "Downloading", missing: "Not on this install" };

function EmbedderLine({ index }: { index: IndexInfo }) {
    const can = useCan();
    const { license_name: licence, license_url: url, state } = index.embedder;
    return (
        <div className="flex flex-col gap-1 border-t px-4 py-2.5 text-sm text-muted-foreground">
            <span className="flex flex-wrap items-center gap-2">
                <IconCpu aria-hidden="true" className="size-4 shrink-0" />
                <span>
                    Embedded by <span className="text-foreground">{index.embedder.name}</span> on
                    this install's CPU
                </span>
                {state !== "ready" && (
                    <Badge variant={state === "pending" ? "info" : "warning"}>
                        {EMBEDDER_STATES[state]}
                    </Badge>
                )}
            </span>
            {downloadsEmbedder(index, can.admin) && (
                <span className="pl-6">
                    {`Sync downloads it first, under the ${licence}. Syncing accepts that licence for this install. `}
                    {url && <ReadLink href={url} />}
                </span>
            )}
        </div>
    );
}

export function IndexOverview({
    row,
    index,
    onAdd,
}: { row: ModelRow; index: IndexInfo; onAdd: () => void }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const sync = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/index/sync", {
                    params: { path: { name: row.key } },
                    body: { accept_license: downloadsEmbedder(index, can.admin) },
                }),
            ),
        onSuccess: changed,
    });
    return (
        <PanelSection
            icon={IconBooks}
            title="Index"
            description="The documents this model answers from, with citations."
            actions={
                can.build && (
                    <>
                        <Button variant="outline" size="sm" onClick={onAdd}>
                            <IconPlus aria-hidden="true" />
                            Add source
                        </Button>
                        <Button
                            size="sm"
                            variant={index.changed || !index.synced_at ? "default" : "outline"}
                            disabled={index.sources.length === 0}
                            loading={sync.isPending || syncing(index)}
                            onClick={() => sync.mutate()}
                        >
                            <IconRefresh aria-hidden="true" />
                            Sync
                        </Button>
                    </>
                )
            }
            flush
        >
            <StatusLine index={index} />
            <Pipeline index={index} />
            <EmbedderLine index={index} />
            {sync.error && (
                <div className="border-t px-4 py-2">
                    <ErrorLine error={sync.error} />
                </div>
            )}
        </PanelSection>
    );
}
