import { IconPlus, IconTrash } from "@tabler/icons-react";
import { Button, FileName, FileTypeIcon, RowAction, RowActions, Tip, cn } from "obp-ui";
import { useState } from "react";
import type { ModelRow } from "~/api/client";
import { api, unwrap } from "~/api/client";
import type { IndexInfo, IndexSourceInfo } from "~/api/indexQueries";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { Clipped, Muted } from "../facts";
import { KIND_ICONS, KIND_LABELS, Readers, useIndexChange } from "./shared";

function FilesTip({ source }: { source: IndexSourceInfo }) {
    const files = source.files ?? [];
    return (
        <ul className="flex flex-col gap-1">
            {files.slice(0, 12).map((file) => (
                <li key={file.name} className="flex min-w-0 items-center gap-1.5">
                    <FileTypeIcon name={file.name} className="size-4 shrink-0" />
                    <FileName name={file.name} className="truncate" />
                </li>
            ))}
            {files.length > 12 && <li>{`${count(files.length - 12)} more`}</li>}
        </ul>
    );
}

function SourceRow({
    source,
    unread,
    onRemove,
}: {
    source: IndexSourceInfo;
    unread: number;
    onRemove?: () => void;
}) {
    const Icon = KIND_ICONS[source.kind];
    const label = (
        <span className="flex min-w-0 items-center gap-2">
            <Icon aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            <Clipped
                text={source.label}
                className={cn(source.kind !== "files" && "font-mono text-sm")}
            />
        </span>
    );
    return (
        <li className="group/row flex min-h-8 min-w-0 items-center gap-3">
            <span className="flex min-w-0 flex-1 items-center gap-2">
                {source.kind === "files" ? (
                    <Tip tip={<FilesTip source={source} />}>{label}</Tip>
                ) : (
                    label
                )}
                <span className="sr-only">{KIND_LABELS[source.kind]}</span>
            </span>
            <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                {`${count(source.documents)} ${source.documents === 1 ? "document" : "documents"}`}
                {unread > 0 && (
                    <span className="text-warning">{` · ${count(unread)} not read`}</span>
                )}
            </span>
            <span className="w-40 shrink-0">
                <Readers groups={source.access_groups} />
            </span>
            {onRemove && (
                <RowActions>
                    <RowAction
                        label={`Remove ${source.label}`}
                        icon={<IconTrash />}
                        destructive
                        onClick={onRemove}
                    />
                </RowActions>
            )}
        </li>
    );
}

export function SourceList({
    row,
    index,
    onAdd,
}: {
    row: ModelRow;
    index: IndexInfo;
    onAdd: () => void;
}) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const ask = (source: IndexSourceInfo) =>
        setConfirmation({
            title: `Remove ${source.label}?`,
            description:
                source.documents > 0
                    ? `Its ${count(source.documents)} ${source.documents === 1 ? "document leaves" : "documents leave"} the index now.${source.kind === "files" ? " The uploaded files are deleted." : ""}`
                    : "It leaves the index now.",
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
    if (index.sources.length === 0) {
        const demo = index.demo_documents?.name;
        return (
            <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-1">
                <Muted>None yet.</Muted>
                {can.build && (
                    <Button variant="link" className="h-auto p-0" onClick={onAdd}>
                        <IconPlus aria-hidden="true" />
                        {demo ? `Add a source, or ${demo}` : "Add a source"}
                    </Button>
                )}
            </div>
        );
    }
    return (
        <>
            <ul aria-label="Sources" className="flex min-w-0 flex-col">
                {index.sources.map((source) => (
                    <SourceRow
                        key={source.id}
                        source={source}
                        unread={
                            index.problems.filter((problem) => problem.source === source.id).length
                        }
                        onRemove={can.build ? () => ask(source) : undefined}
                    />
                ))}
            </ul>
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </>
    );
}
