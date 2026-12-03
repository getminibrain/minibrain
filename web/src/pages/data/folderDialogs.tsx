import { IconFolder, IconStack2 } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Input,
    Tree,
    type TreeNode,
} from "obp-ui";
import { useEffect, useState } from "react";
import { type DatasetSummary, api, unwrap } from "~/api/client";
import { type DatasetFolder, dataKeys } from "~/api/dataQueries";
import { keys } from "~/api/queries";
import { FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { plural } from "~/lib/format";
import {
    DATASETS_GROUP,
    type FolderIndex,
    type ItemRef,
    datasetNamed,
    folderPath,
    insideFolder,
    itemHref,
    parseItem,
    siblingNamed,
} from "./catalogue";
import { useDataRefresh } from "./parts";

export type Movable = { kind: "dataset"; id: string } | { kind: "folder"; id: number };

export type MoveTarget = { item: Movable; name: string; from: number | null };

export function folderRef(id: number | null): ItemRef {
    return id === null ? DATASETS_GROUP : { kind: "folder", id };
}

export function folderOf(item: ItemRef | null): number | null | undefined {
    if (item?.kind === "folder") {
        return item.id;
    }
    return item?.kind === "group" && item.id === "datasets" ? null : undefined;
}

export function useMoveItem() {
    const client = useQueryClient();
    const settle = () =>
        Promise.all([
            client.invalidateQueries({ queryKey: keys.datasets }),
            client.invalidateQueries({ queryKey: dataKeys.datasetFolders }),
        ]);
    return useMutation({
        mutationFn: async ({ item, into }: { item: Movable; into: number | null }) => {
            if (item.kind === "dataset") {
                await unwrap(
                    api.PUT("/api/datasets/{slug}/folder", {
                        params: { path: { slug: item.id } },
                        body: { folder_id: into },
                    }),
                );
            } else {
                await unwrap(
                    api.PUT("/api/dataset-folders/{folder_id}/parent", {
                        params: { path: { folder_id: item.id } },
                        body: { parent_id: into },
                    }),
                );
            }
        },
        onMutate: async ({ item, into }) => {
            await Promise.all([
                client.cancelQueries({ queryKey: keys.datasets, exact: true }),
                client.cancelQueries({ queryKey: dataKeys.datasetFolders }),
            ]);
            const before = {
                datasets: client.getQueryData<DatasetSummary[]>(keys.datasets),
                folders: client.getQueryData<DatasetFolder[]>(dataKeys.datasetFolders),
            };
            if (item.kind === "dataset") {
                client.setQueryData<DatasetSummary[]>(keys.datasets, (rows) =>
                    rows?.map((row) => (row.slug === item.id ? { ...row, folder_id: into } : row)),
                );
            } else {
                client.setQueryData<DatasetFolder[]>(dataKeys.datasetFolders, (rows) =>
                    rows?.map((row) => (row.id === item.id ? { ...row, parent_id: into } : row)),
                );
            }
            return before;
        },
        onError: (_error, _move, before) => {
            client.setQueryData(keys.datasets, before?.datasets);
            client.setQueryData(dataKeys.datasetFolders, before?.folders);
        },
        onSettled: settle,
    });
}

function moveProblem(index: FolderIndex, target: MoveTarget, into: number | null) {
    if (target.item.kind === "dataset") {
        const taken = datasetNamed(index.datasets.get(into) ?? [], target.name, target.item.id);
        return taken
            ? `${folderPath(index, into)} already has a dataset called ${taken.name}`
            : null;
    }
    const taken = siblingNamed(index, into, target.name, target.item.id);
    return taken ? `${folderPath(index, into)} already has a folder called ${taken.name}` : null;
}

export function NameDialog({
    open,
    title,
    description,
    initial,
    submitLabel,
    problem,
    onOpenChange,
    onSubmit,
}: {
    open: boolean;
    title: string;
    description: string;
    initial: string;
    submitLabel: string;
    problem: (name: string) => string | null;
    onOpenChange: (open: boolean) => void;
    onSubmit: (name: string) => Promise<unknown>;
}) {
    const [name, setName] = useState(initial);
    const save = useMutation({
        mutationFn: () => onSubmit(name.trim()),
        onSuccess: () => onOpenChange(false),
    });
    const reset = save.reset;
    useEffect(() => {
        if (open) {
            setName(initial);
            reset();
        }
    }, [open, initial, reset]);
    const settled = save.isPending || save.isSuccess;
    const clash = name.trim() && !settled ? problem(name) : null;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <form
                    className="contents"
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (!clash) {
                            save.mutate();
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>{title}</DialogTitle>
                        <DialogDescription>{description}</DialogDescription>
                    </DialogHeader>
                    <FormRows labels="compact">
                        <FormRow id="dataset-folder-name" label="Name">
                            <Input
                                id="dataset-folder-name"
                                value={name}
                                maxLength={120}
                                autoFocus
                                aria-invalid={clash ? true : undefined}
                                onChange={(event) => setName(event.target.value)}
                            />
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={clash ?? save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={!name.trim() || !!clash}
                            loading={save.isPending}
                        >
                            {submitLabel}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function NewFolderDialog({
    open,
    parentId,
    index,
    onOpenChange,
    onCreated,
}: {
    open: boolean;
    parentId: number | null;
    index: FolderIndex;
    onOpenChange: (open: boolean) => void;
    onCreated: (folder: DatasetFolder) => void;
}) {
    const refresh = useDataRefresh();
    return (
        <NameDialog
            open={open}
            title="New folder"
            description={`In ${folderPath(index, parentId)}. Folders only organise datasets; they change nothing a model trains on.`}
            initial=""
            submitLabel="Create folder"
            problem={(name) => {
                const taken = siblingNamed(index, parentId, name);
                return taken ? `There is already a folder called ${taken.name} here` : null;
            }}
            onOpenChange={onOpenChange}
            onSubmit={async (name) => {
                const folder = await unwrap(
                    api.POST("/api/dataset-folders", { body: { name, parent_id: parentId } }),
                );
                await refresh();
                onCreated(folder);
            }}
        />
    );
}

export function RenameFolderDialog({
    open,
    folder,
    index,
    onOpenChange,
}: {
    open: boolean;
    folder: DatasetFolder;
    index: FolderIndex;
    onOpenChange: (open: boolean) => void;
}) {
    const refresh = useDataRefresh();
    return (
        <NameDialog
            open={open}
            title="Rename folder"
            description={`In ${folderPath(index, folder.parent_id)}.`}
            initial={folder.name}
            submitLabel="Rename"
            problem={(name) => {
                const taken = siblingNamed(index, folder.parent_id, name, folder.id);
                return taken ? `There is already a folder called ${taken.name} here` : null;
            }}
            onOpenChange={onOpenChange}
            onSubmit={async (name) => {
                await unwrap(
                    api.PATCH("/api/dataset-folders/{folder_id}", {
                        params: { path: { folder_id: folder.id } },
                        body: { name },
                    }),
                );
                await refresh();
            }}
        />
    );
}

function folderChoices(
    index: FolderIndex,
    parent: number | null,
    blocked: Set<number>,
    current: number | null,
): TreeNode[] {
    return (index.folders.get(parent) ?? [])
        .filter((folder) => !blocked.has(folder.id))
        .map((folder) => ({
            id: itemHref({ kind: "folder", id: folder.id }),
            label: folder.name,
            icon: <IconFolder />,
            meta: folder.id === current ? "Current" : undefined,
            children: folderChoices(index, folder.id, blocked, current),
        }));
}

function branchIds(nodes: TreeNode[]): string[] {
    return nodes.flatMap((node) => [node.id, ...branchIds(node.children ?? [])]);
}

export function MoveDialog({
    targets,
    index,
    onOpenChange,
    onMoved,
}: {
    targets: MoveTarget[] | null;
    index: FolderIndex;
    onOpenChange: (open: boolean) => void;
    onMoved?: () => void;
}) {
    const move = useMoveItem();
    const [chosen, setChosen] = useState<string | null>(null);
    const moveAll = useMutation({
        mutationFn: async (into: number | null) => {
            for (const target of targets ?? []) {
                if (target.from !== into) {
                    await move.mutateAsync({ item: target.item, into });
                }
            }
        },
        onSuccess: () => {
            onMoved?.();
            onOpenChange(false);
        },
    });
    const reset = moveAll.reset;
    const first = targets?.[0] ?? null;
    const from = first?.from ?? null;
    const together = (targets ?? []).every((target) => target.from === from);
    const opened = targets
        ? targets.map((target) => `${target.item.kind}:${target.item.id}`).join(",")
        : null;
    useEffect(() => {
        if (opened !== null) {
            setChosen(itemHref(folderRef(from)));
            reset();
        }
    }, [opened, from, reset]);
    const folders = (targets ?? []).flatMap((target) =>
        target.item.kind === "folder" ? [target.item.id] : [],
    );
    const blocked = new Set(folders.flatMap((id) => insideFolder(index, id)));
    const nodes: TreeNode[] = [
        {
            id: itemHref(DATASETS_GROUP),
            label: "Datasets",
            icon: <IconStack2 />,
            meta: together && from === null ? "Current" : undefined,
            children: folderChoices(index, null, blocked, from),
        },
    ];
    const into = folderOf(parseItem(chosen));
    const problem =
        into === undefined
            ? null
            : ((targets ?? [])
                  .map((target) => moveProblem(index, target, into))
                  .find((found) => found !== null) ?? null);
    const unchanged = into === undefined || (targets ?? []).every((target) => target.from === into);
    const many = (targets?.length ?? 0) > 1;
    return (
        <Dialog open={targets !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <form
                    className="contents"
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (targets && into !== undefined && !unchanged && !problem) {
                            moveAll.mutate(into);
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>
                            {many
                                ? `Move ${plural(targets?.length ?? 0, "item")}`
                                : `Move ${first?.name ?? ""}`}
                        </DialogTitle>
                        <DialogDescription>
                            {`Pick the folder ${many ? "they go" : "it goes"} into.${folders.length > 0 ? " Everything inside a folder moves along." : ""}`}
                        </DialogDescription>
                    </DialogHeader>
                    <div className="max-h-72 overflow-y-auto rounded-lg border">
                        <Tree
                            aria-label="Folders"
                            nodes={nodes}
                            selectedId={chosen}
                            onSelect={setChosen}
                            defaultExpandedIds={branchIds(nodes)}
                        />
                    </div>
                    <ErrorLine error={problem ?? moveAll.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={unchanged || !!problem}
                            loading={moveAll.isPending}
                        >
                            Move
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
