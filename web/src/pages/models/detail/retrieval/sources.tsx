import { IconPlus, IconStack2, IconTrash } from "@tabler/icons-react";
import {
    Button,
    FileName,
    FileTypeIcon,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { useState } from "react";
import type { ModelRow } from "~/api/client";
import { api, unwrap } from "~/api/client";
import type { IndexInfo, IndexSourceInfo } from "~/api/indexQueries";
import { PanelSection } from "~/components/Section";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { KIND_ICONS, KIND_LABELS, Readers, useIndexChange } from "./shared";

const FILES_SHOWN = 4;

function FileList({ source }: { source: IndexSourceInfo }) {
    const files = source.files ?? [];
    if (files.length === 0) {
        return null;
    }
    const more = files.length - FILES_SHOWN;
    return (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 text-sm">
            {files.slice(0, FILES_SHOWN).map((file) => (
                <li key={file.name} className="flex min-w-0 max-w-full items-center gap-1.5">
                    <FileTypeIcon name={file.name} className="size-4 shrink-0" />
                    <FileName name={file.name} className="truncate" />
                </li>
            ))}
            {more > 0 && <li className="text-muted-foreground">{`${count(more)} more`}</li>}
        </ul>
    );
}

function ShareBar({ share }: { share: number }) {
    return (
        <div className="px-4 pb-3">
            <div className="h-1 overflow-hidden rounded-full bg-muted">
                <div
                    className="h-full rounded-full bg-primary"
                    style={{ width: `${Math.round(share * 100)}%` }}
                />
            </div>
        </div>
    );
}

function SourceCard({
    source,
    total,
    unread,
    onRemove,
}: {
    source: IndexSourceInfo;
    total: number;
    unread: number;
    onRemove?: () => void;
}) {
    const Icon = KIND_ICONS[source.kind];
    const share = total > 0 ? source.documents / total : 0;
    return (
        <li className="flex min-w-0 flex-col rounded-lg border bg-card">
            <div className="flex items-start gap-3 p-4">
                <span className="flex size-9 shrink-0 items-center justify-center rounded-md border bg-secondary text-muted-foreground">
                    <Icon aria-hidden="true" className="size-5" />
                </span>
                <div className="flex min-w-0 flex-1 flex-col">
                    <span
                        className={cn(
                            "truncate font-medium",
                            source.kind !== "files" && "font-mono",
                        )}
                    >
                        {source.label}
                    </span>
                    <span className="text-sm text-muted-foreground">
                        {KIND_LABELS[source.kind]}
                    </span>
                </div>
                <div className="flex shrink-0 flex-col items-end">
                    <span className="font-semibold tabular-nums">{count(source.documents)}</span>
                    <span className="text-sm text-muted-foreground">
                        {source.documents === 1 ? "document" : "documents"}
                    </span>
                    {unread > 0 && (
                        <span className="text-sm text-warning tabular-nums">
                            {`${count(unread)} not read`}
                        </span>
                    )}
                </div>
                {onRemove && (
                    <Tooltip>
                        <TooltipTrigger asChild>
                            <Button
                                variant="ghost"
                                size="icon"
                                className="-mt-1 -mr-2"
                                aria-label={`Remove ${source.label}`}
                                onClick={onRemove}
                            >
                                <IconTrash aria-hidden="true" />
                            </Button>
                        </TooltipTrigger>
                        <TooltipContent>Remove</TooltipContent>
                    </Tooltip>
                )}
            </div>
            <ShareBar share={share} />
            <FileList source={source} />
            <div className="mt-auto flex items-center gap-3 border-t px-4 py-2 text-sm">
                <span className="shrink-0 text-muted-foreground">Who may read it</span>
                <Readers labels={source.labels} />
            </div>
        </li>
    );
}

function AddCard({ onAdd }: { onAdd: () => void }) {
    return (
        <li className="flex">
            <button
                type="button"
                onClick={onAdd}
                className="flex min-h-36 flex-1 flex-col items-center justify-center gap-2 rounded-lg border border-dashed text-muted-foreground transition-colors duration-150 hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none motion-reduce:transition-none"
            >
                <IconPlus aria-hidden="true" className="size-5" />
                <span className="font-medium">Add source</span>
                <span className="text-sm">Files, a server folder, a bucket or a table</span>
            </button>
        </li>
    );
}

const STEPS = [
    ["Add a source", "Upload files, or point it at a server folder, a bucket or a table."],
    ["Sync", "minibrain reads, splits and embeds them on this install."],
    ["Try a search", "See the chunks a question gets before anyone asks."],
] as const;

function FirstSteps({
    onAdd,
    build,
    demo,
}: { onAdd: () => void; build: boolean; demo: string | null }) {
    return (
        <div className="flex flex-col rounded-lg border bg-card">
            <ol className="grid grid-cols-3 divide-x">
                {STEPS.map(([title, detail], position) => (
                    <li key={title} className="flex gap-3 p-4">
                        <span
                            className={cn(
                                "flex size-6 shrink-0 items-center justify-center rounded-full border text-sm font-medium tabular-nums",
                                position === 0 &&
                                    "border-primary bg-primary text-primary-foreground",
                            )}
                        >
                            {position + 1}
                        </span>
                        <span className="flex min-w-0 flex-col gap-0.5">
                            {position === 0 && build ? (
                                <button
                                    type="button"
                                    onClick={onAdd}
                                    className="self-start font-medium text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                                >
                                    {title}
                                </button>
                            ) : (
                                <span className="font-medium">{title}</span>
                            )}
                            <span className="text-sm text-muted-foreground">
                                {position === 0 && demo && build
                                    ? `${detail} Or start with ${demo}, bundled with minibrain.`
                                    : detail}
                            </span>
                        </span>
                    </li>
                ))}
            </ol>
        </div>
    );
}

export function SourcesSection({
    row,
    index,
    onAdd,
}: { row: ModelRow; index: IndexInfo; onAdd: () => void }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const ask = (source: IndexSourceInfo) =>
        setConfirmation({
            title: `Remove ${source.label}?`,
            description:
                "Its documents leave the index on the next sync. Uploaded files are deleted.",
            confirmLabel: "Remove source",
            destructive: true,
            run: async () =>
                changed(
                    await unwrap(
                        api.DELETE("/api/models/{name}/index/sources/{source_id}", {
                            params: { path: { name: row.key, source_id: source.id } },
                        }),
                    ),
                ),
        });
    const total = index.sources.reduce((sum, source) => sum + source.documents, 0);
    return (
        <PanelSection
            icon={IconStack2}
            title="Sources"
            description="Where its documents come from, and who may read each one."
            bare
        >
            {index.sources.length === 0 ? (
                <FirstSteps
                    onAdd={onAdd}
                    build={can.build}
                    demo={index.demo_documents?.name ?? null}
                />
            ) : (
                <ul className="grid gap-3 xl:grid-cols-2">
                    {index.sources.map((source) => (
                        <SourceCard
                            key={source.id}
                            source={source}
                            total={total}
                            unread={
                                index.problems.filter((problem) => problem.source === source.id)
                                    .length
                            }
                            onRemove={can.build ? () => ask(source) : undefined}
                        />
                    ))}
                    {can.build && <AddCard onAdd={onAdd} />}
                </ul>
            )}
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </PanelSection>
    );
}
