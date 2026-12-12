import { useMutation } from "@tanstack/react-query";
import { ConfirmDialog } from "obp-ui";
import { type DatasetSummary, type SourceSummary, api, succeed, unwrap } from "~/api/client";
import type { DatasetFolder } from "~/api/dataQueries";
import { datasetDeleteNote } from "~/lib/datasetUse";
import { removalText } from "./DatasetFolders";
import { DependentsList } from "./UsedBy";
import {
    type FolderIndex,
    type ItemRef,
    groupOf,
    sourceNameProblem,
    sourceRef,
    usesSource,
} from "./catalogue";
import {
    MoveDialog,
    type MoveTarget,
    NameDialog,
    NewFolderDialog,
    RenameFolderDialog,
    folderRef,
} from "./folderDialogs";
import { useDataRefresh } from "./parts";
import { datasetsReading, modelsUsing } from "./usedItems";

export type TreeAction =
    | { kind: "new-folder"; parentId: number | null }
    | { kind: "rename-folder"; folder: DatasetFolder }
    | { kind: "rename-source"; source: SourceSummary }
    | { kind: "move"; target: MoveTarget }
    | { kind: "delete-folder"; folder: DatasetFolder }
    | { kind: "delete-dataset"; dataset: DatasetSummary }
    | { kind: "delete-source"; source: SourceSummary };

type Removal =
    | { kind: "folder"; folder: DatasetFolder }
    | { kind: "dataset"; dataset: DatasetSummary }
    | { kind: "source"; source: SourceSummary };

function removedRef(removal: Removal): ItemRef {
    if (removal.kind === "folder") {
        return { kind: "folder", id: removal.folder.id };
    }
    if (removal.kind === "dataset") {
        return { kind: "dataset", id: removal.dataset.slug };
    }
    return sourceRef(removal.source);
}

function parentRef(removal: Removal): ItemRef {
    if (removal.kind === "folder") {
        return folderRef(removal.folder.parent_id);
    }
    if (removal.kind === "dataset") {
        return folderRef(removal.dataset.folder_id ?? null);
    }
    return { kind: "group", id: groupOf(removal.source.kind).id };
}

function sameItem(a: ItemRef, b: ItemRef): boolean {
    return a.kind === b.kind && a.id === b.id;
}

export function useRemoveItem(selected: ItemRef, onSelect: (item: ItemRef) => void) {
    const refresh = useDataRefresh();
    return useMutation({
        mutationFn: (removal: Removal) => {
            if (removal.kind === "folder") {
                return succeed(
                    api.DELETE("/api/dataset-folders/{folder_id}", {
                        params: { path: { folder_id: removal.folder.id } },
                    }),
                );
            }
            if (removal.kind === "dataset") {
                return succeed(
                    api.DELETE("/api/datasets/{slug}", {
                        params: { path: { slug: removal.dataset.slug } },
                    }),
                );
            }
            return succeed(
                api.DELETE("/api/sources/{source_id}", {
                    params: { path: { source_id: removal.source.id } },
                }),
            );
        },
        onSuccess: async (_result, removal) => {
            if (sameItem(selected, removedRef(removal))) {
                onSelect(parentRef(removal));
            }
            await refresh();
        },
    });
}

function removalCopy(action: TreeAction, index: FolderIndex, datasets: DatasetSummary[]) {
    if (action.kind === "delete-folder") {
        return {
            title: `Delete ${action.folder.name}?`,
            description: removalText(index, action.folder),
            confirmLabel: "Delete folder",
            removal: { kind: "folder", folder: action.folder } as Removal,
        };
    }
    if (action.kind === "delete-dataset") {
        return {
            title: `Delete ${action.dataset.name}?`,
            description: datasetDeleteNote(action.dataset.model_names ?? []),
            confirmLabel: "Delete",
            removal: { kind: "dataset", dataset: action.dataset } as Removal,
            blocked: action.dataset.delete_lock ?? null,
            used: modelsUsing(action.dataset),
        };
    }
    if (action.kind === "delete-source") {
        const source = action.source;
        const readers = datasets.filter((dataset) => usesSource(dataset, source.id));
        return {
            title: `Delete ${action.source.name}?`,
            description:
                action.source.kind === "upload"
                    ? "The stored copy and its staged table go. This cannot be undone."
                    : "minibrain stops reading it; the data stays where it is.",
            confirmLabel: "Delete",
            removal: { kind: "source", source: action.source } as Removal,
            blocked: readers.length > 0 ? "Delete or change these datasets first." : null,
            used: datasetsReading(readers),
        };
    }
    return null;
}

export function TreeActionDialogs({
    action,
    index,
    sources,
    datasets,
    onClose,
    onSelect,
    onRemove,
}: {
    action: TreeAction | null;
    index: FolderIndex;
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    onClose: () => void;
    onSelect: (item: ItemRef) => void;
    onRemove: (removal: Removal) => Promise<unknown>;
}) {
    const refresh = useDataRefresh();
    const close = (open: boolean) => {
        if (!open) {
            onClose();
        }
    };
    const removal = action ? removalCopy(action, index, datasets) : null;
    const renamingSource = action?.kind === "rename-source" ? action.source : null;
    return (
        <>
            <NewFolderDialog
                open={action?.kind === "new-folder"}
                parentId={action?.kind === "new-folder" ? action.parentId : null}
                index={index}
                onOpenChange={close}
                onCreated={(created) => onSelect({ kind: "folder", id: created.id })}
            />
            {action?.kind === "rename-folder" && (
                <RenameFolderDialog
                    open
                    folder={action.folder}
                    index={index}
                    onOpenChange={close}
                />
            )}
            <NameDialog
                open={renamingSource !== null}
                title="Rename source"
                description={
                    renamingSource
                        ? `Its table stays ${renamingSource.table}, so dataset SQL keeps working.`
                        : ""
                }
                initial={renamingSource?.name ?? ""}
                submitLabel="Rename"
                problem={(name) => sourceNameProblem(sources, name, renamingSource?.id)}
                onOpenChange={close}
                onSubmit={async (name) => {
                    if (renamingSource) {
                        await unwrap(
                            api.PATCH("/api/sources/{source_id}", {
                                params: { path: { source_id: renamingSource.id } },
                                body: { name },
                            }),
                        );
                        await refresh();
                    }
                }}
            />
            <MoveDialog
                targets={action?.kind === "move" ? [action.target] : null}
                index={index}
                onOpenChange={close}
            />
            {removal && (
                <ConfirmDialog
                    open
                    onOpenChange={close}
                    title={removal.title}
                    description={removal.description}
                    confirmLabel={removal.confirmLabel}
                    destructive
                    blocked={"blocked" in removal ? removal.blocked : null}
                    onConfirm={() => onRemove(removal.removal).catch(() => undefined)}
                >
                    {"used" in removal && removal.used && <DependentsList items={removal.used} />}
                </ConfirmDialog>
            )}
        </>
    );
}
