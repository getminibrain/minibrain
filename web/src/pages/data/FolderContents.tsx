import { IconFolder, IconFolderDown, IconTable, IconTrash, IconX } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Button,
    DataGrid,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Link,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { api, succeed } from "~/api/client";
import { DemoBadge } from "~/components/DemoBadge";
import { ErrorLine } from "~/components/Section";
import { When } from "~/components/When";
import { count, plural } from "~/lib/format";
import { timeValue } from "~/lib/time";
import { type FolderIndex, type ItemRef, datasetsInside, itemHref } from "./catalogue";
import { type Movable, MoveDialog, type MoveTarget } from "./folderDialogs";
import { FILL, FILL_GRID, useDataRefresh } from "./parts";

type ContentRow = {
    key: string;
    item: ItemRef;
    name: string;
    folder: boolean;
    demo: boolean;
    detail: string;
    amount: number | null;
    models: number;
    updated: string | null;
};

const CONTENT_COLUMNS: ColumnDef<ContentRow, unknown>[] = [
    {
        id: "name",
        header: "Name",
        meta: { description: "The folder or dataset; it opens it." },
        accessorFn: (row) => row.name.toLowerCase(),
        cell: ({ row }) => (
            <span className="flex min-w-0 items-center gap-2">
                <span aria-hidden="true" className="shrink-0 text-muted-foreground [&>svg]:size-4">
                    {row.original.folder ? <IconFolder /> : <IconTable />}
                </span>
                <Link href={itemHref(row.original.item)} className="truncate">
                    {row.original.name}
                </Link>
                <DemoBadge demo={row.original.demo} />
            </span>
        ),
    },
    {
        id: "contents",
        header: "Contents",
        meta: { description: "Rows in a dataset, or the datasets inside a folder." },
        accessorFn: (row) => row.amount ?? undefined,
        sortUndefined: "last",
        cell: ({ row }) => <span className="tabular-nums">{row.original.detail}</span>,
    },
    {
        id: "models",
        header: "Models",
        meta: { description: "Models that use the dataset, or any dataset inside the folder." },
        accessorKey: "models",
        cell: ({ row }) => <span className="tabular-nums">{count(row.original.models)}</span>,
    },
    {
        id: "updated",
        header: "Updated",
        meta: { description: "When the dataset last changed." },
        accessorFn: (row) => timeValue(row.updated),
        sortUndefined: "last",
        cell: ({ row }) => <When value={row.original.updated} />,
    },
];

function contentRows(index: FolderIndex, folderId: number | null): ContentRow[] {
    const folders = (index.folders.get(folderId) ?? []).map((folder) => {
        const inside = datasetsInside(index, folder.id);
        return {
            key: itemHref({ kind: "folder", id: folder.id }),
            item: { kind: "folder", id: folder.id } as ItemRef,
            name: folder.name,
            folder: true,
            demo: false,
            detail: plural(inside.length, "dataset"),
            amount: inside.length,
            models: new Set(inside.flatMap((dataset) => dataset.models)).size,
            updated: null,
        };
    });
    const datasets = (index.datasets.get(folderId) ?? []).map((dataset) => ({
        key: itemHref({ kind: "dataset", id: dataset.slug }),
        item: { kind: "dataset", id: dataset.slug } as ItemRef,
        name: dataset.name,
        folder: false,
        demo: dataset.demo ?? false,
        detail: dataset.rows === null ? "–" : plural(dataset.rows, "row"),
        amount: dataset.rows,
        models: dataset.models.length,
        updated: dataset.updated_at,
    }));
    return [...folders, ...datasets];
}

function contentsLabel(rows: ContentRow[]): string {
    const folders = rows.filter((row) => row.folder).length;
    const datasets = rows.length - folders;
    return [datasets ? plural(datasets, "dataset") : "", folders ? plural(folders, "folder") : ""]
        .filter(Boolean)
        .join(" and ");
}

function removalNote(row: ContentRow): string {
    if (row.folder) {
        return `${row.detail} inside, moved up`;
    }
    return row.models > 0
        ? `Used by ${plural(row.models, "model")}; their trained versions stay`
        : row.detail;
}

function DeleteContentsDialog({
    rows,
    onOpenChange,
    onDeleted,
}: {
    rows: ContentRow[] | null;
    onOpenChange: (open: boolean) => void;
    onDeleted: () => void;
}) {
    const refresh = useDataRefresh();
    const chosen = rows ?? [];
    const remove = useMutation({
        mutationFn: async () => {
            for (const row of [...chosen].sort((a, b) => Number(a.folder) - Number(b.folder))) {
                if (row.item.kind === "folder") {
                    await succeed(
                        api.DELETE("/api/dataset-folders/{folder_id}", {
                            params: { path: { folder_id: Number(row.item.id) } },
                        }),
                    );
                } else {
                    await succeed(
                        api.DELETE("/api/datasets/{slug}", {
                            params: { path: { slug: String(row.item.id) } },
                        }),
                    );
                }
            }
        },
        onSuccess: () => {
            onDeleted();
            onOpenChange(false);
        },
        onSettled: refresh,
    });
    const folders = chosen.some((row) => row.folder);
    return (
        <Dialog open={rows !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>{`Delete ${contentsLabel(chosen)}?`}</DialogTitle>
                    <DialogDescription>
                        {`Datasets go with their checks and the versions no model uses.${folders ? " A deleted folder's contents move up a level; nothing inside is deleted." : ""} This cannot be undone.`}
                    </DialogDescription>
                </DialogHeader>
                <ul className="flex max-h-64 flex-col divide-y overflow-y-auto rounded-lg border">
                    {chosen.map((row) => (
                        <li key={row.key} className="flex items-center gap-3 px-3 py-2.5">
                            <span
                                aria-hidden="true"
                                className="flex size-8 shrink-0 items-center justify-center rounded-md border bg-background text-muted-foreground [&>svg]:size-4"
                            >
                                {row.folder ? <IconFolder /> : <IconTable />}
                            </span>
                            <span className="flex min-w-0 flex-col">
                                <span className="truncate font-medium">{row.name}</span>
                                <span className="truncate text-sm text-muted-foreground">
                                    {removalNote(row)}
                                </span>
                            </span>
                        </li>
                    ))}
                </ul>
                <ErrorLine error={remove.error} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant="destructive"
                        loading={remove.isPending}
                        onClick={() => remove.mutate()}
                    >
                        {`Delete ${contentsLabel(chosen)}`}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function FolderContents({
    index,
    folderId,
    empty,
    onSelect,
}: {
    index: FolderIndex;
    folderId: number | null;
    empty: ReactNode;
    onSelect: (item: ItemRef) => void;
}) {
    const rows = contentRows(index, folderId);
    const [selected, setSelected] = useState<string[]>([]);
    const [moving, setMoving] = useState<MoveTarget[] | null>(null);
    const [deleting, setDeleting] = useState<ContentRow[] | null>(null);
    const [scope, setScope] = useState(folderId);
    if (scope !== folderId) {
        setScope(folderId);
        setSelected([]);
    }
    const chosen = rows.filter((row) => selected.includes(row.key));
    const clear = () => setSelected([]);
    return (
        <div className={`${FILL} gap-3`}>
            {chosen.length > 0 && (
                <div className="flex min-h-8 flex-wrap items-center gap-2">
                    <span className="font-medium tabular-nums">{`${chosen.length} selected`}</span>
                    <Button variant="outline" size="sm" onClick={clear}>
                        <IconX />
                        Clear selection
                    </Button>
                    <div className="ml-auto flex flex-wrap items-center gap-2">
                        <Button
                            variant="outline"
                            size="sm"
                            onClick={() =>
                                setMoving(
                                    chosen.map((row) => ({
                                        item: row.item as Movable,
                                        name: row.name,
                                        from: folderId,
                                    })),
                                )
                            }
                        >
                            <IconFolderDown />
                            Move to…
                        </Button>
                        <Button variant="destructive" size="sm" onClick={() => setDeleting(chosen)}>
                            <IconTrash />
                            Delete
                        </Button>
                    </div>
                </div>
            )}
            <DataGrid
                columns={CONTENT_COLUMNS}
                rows={rows}
                getRowId={(row) => row.key}
                onOpen={(row) => onSelect(row.item)}
                rowLabel={(row) => `${row.folder ? "Folder" : "Dataset"} ${row.name}`}
                selectedIds={selected}
                onSelectedIdsChange={setSelected}
                empty={empty}
                maxHeight="100%"
                className={FILL_GRID}
            />
            <MoveDialog
                targets={moving}
                index={index}
                onOpenChange={(open) => !open && setMoving(null)}
                onMoved={clear}
            />
            <DeleteContentsDialog
                rows={deleting}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDeleted={clear}
            />
        </div>
    );
}
