import { IconFolderDown, IconPencil, IconPlus } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { Button, ConfirmDialog, DropdownMenuItem, Link } from "obp-ui";
import { Fragment, useState } from "react";
import { type DatasetSummary, api, succeed } from "~/api/client";
import type { DatasetFolder } from "~/api/dataQueries";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import { ErrorLine, Stat } from "~/components/Section";
import { count, plural } from "~/lib/format";
import { FolderContents } from "./FolderContents";
import { type DemoDataRemoval, RemoveDemoDataButton } from "./RemoveDemoData";
import {
    DATASETS_GROUP,
    type FolderIndex,
    type ItemRef,
    datasetNamed,
    datasetsInside,
    folderPath,
    folderTrail,
    itemHref,
    siblingNamed,
} from "./catalogue";
import { MoveDialog, type MoveTarget, RenameFolderDialog, folderRef } from "./folderDialogs";
import { FILL, ItemHeader, ItemMenu, useDataRefresh } from "./parts";

export function PathLinks({ index, folderId }: { index: FolderIndex; folderId: number | null }) {
    const steps = [
        { label: "Datasets", item: DATASETS_GROUP },
        ...folderTrail(index, folderId).map((folder) => ({
            label: folder.name,
            item: { kind: "folder", id: folder.id } as ItemRef,
        })),
    ];
    return (
        <>
            {steps.map((step, position) => (
                <Fragment key={itemHref(step.item)}>
                    {position > 0 && " / "}
                    <Link href={itemHref(step.item)} className="text-primary">
                        {step.label}
                    </Link>
                </Fragment>
            ))}
        </>
    );
}

export function removalText(index: FolderIndex, folder: DatasetFolder): string {
    const folders = index.folders.get(folder.id) ?? [];
    const datasets = index.datasets.get(folder.id) ?? [];
    if (folders.length + datasets.length === 0) {
        return "The folder is empty. Nothing else changes.";
    }
    const parts = [
        folders.length ? plural(folders.length, "folder") : "",
        datasets.length ? plural(datasets.length, "dataset") : "",
    ].filter(Boolean);
    const above = index.datasets.get(folder.parent_id) ?? [];
    const clash =
        folders.some((child) => siblingNamed(index, folder.parent_id, child.name, folder.id)) ||
        datasets.some((dataset) => datasetNamed(above, dataset.name, dataset.slug));
    const parent = folder.parent_id === null ? "Datasets" : folderPath(index, folder.parent_id);
    return `Its ${parts.join(" and ")} ${folders.length + datasets.length === 1 ? "moves" : "move"} up to ${parent}; nothing inside is deleted.${clash ? " One whose name is taken there gets a number added." : ""}`;
}

export function FolderDetail({
    folder,
    index,
    onSelect,
    onNewDataset,
}: {
    folder: DatasetFolder;
    index: FolderIndex;
    onSelect: (item: ItemRef) => void;
    onNewDataset: () => void;
}) {
    const refresh = useDataRefresh();
    const [renaming, setRenaming] = useState(false);
    const [moving, setMoving] = useState<MoveTarget | null>(null);
    const [deleting, setDeleting] = useState(false);
    const subfolders = index.folders.get(folder.id) ?? [];
    const direct = index.datasets.get(folder.id) ?? [];
    const inside = datasetsInside(index, folder.id);
    const models = new Set(inside.flatMap((dataset) => dataset.models));
    const remove = useMutation({
        mutationFn: () =>
            succeed(
                api.DELETE("/api/dataset-folders/{folder_id}", {
                    params: { path: { folder_id: folder.id } },
                }),
            ),
        onSuccess: async () => {
            onSelect(folderRef(folder.parent_id));
            await refresh();
        },
    });
    const afterDemoRemoval = (done: DemoDataRemoval) => {
        const kept = new Set(done.kept.map((item) => item.key));
        const stays = direct.some((dataset) => !dataset.demo || kept.has(dataset.slug));
        if (!stays && subfolders.length === 0) {
            onSelect(folderRef(folder.parent_id));
        }
    };
    return (
        <div className={`${FILL} gap-6`}>
            <ItemHeader
                title={folder.name}
                detail={
                    <>
                        {"Folder in "}
                        <PathLinks index={index} folderId={folder.parent_id} />
                    </>
                }
                actions={
                    <>
                        {folder.demo && <RemoveDemoDataButton onRemoved={afterDemoRemoval} />}
                        <Button onClick={onNewDataset}>
                            <IconPlus />
                            New dataset
                        </Button>
                        <ItemMenu name={folder.name}>
                            <DropdownMenuItem onSelect={() => setRenaming(true)}>
                                <IconPencil />
                                Rename
                            </DropdownMenuItem>
                            <DropdownMenuItem
                                onSelect={() =>
                                    setMoving({
                                        item: { kind: "folder", id: folder.id },
                                        name: folder.name,
                                        from: folder.parent_id,
                                    })
                                }
                            >
                                <IconFolderDown />
                                Move to…
                            </DropdownMenuItem>
                            <DeleteMenuItem blocked={null} onSelect={() => setDeleting(true)} />
                        </ItemMenu>
                    </>
                }
            />
            <ErrorLine error={remove.error} />
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Folders" value={count(subfolders.length)} />
                <Stat label="Datasets" value={count(direct.length)} />
                <Stat label="Datasets at all levels" value={count(inside.length)} />
                <Stat label="Models using them" value={count(models.size)} />
            </div>
            <FolderContents
                index={index}
                folderId={folder.id}
                onSelect={onSelect}
                empty={
                    <p className="text-muted-foreground">
                        Empty. Use New dataset above, drag datasets or folders onto it in the list,
                        or use Move to… on one.
                    </p>
                }
            />
            <RenameFolderDialog
                open={renaming}
                folder={folder}
                index={index}
                onOpenChange={setRenaming}
            />
            <MoveDialog
                targets={moving ? [moving] : null}
                index={index}
                onOpenChange={(open) => !open && setMoving(null)}
            />
            <ConfirmDialog
                open={deleting}
                onOpenChange={setDeleting}
                title={`Delete ${folder.name}?`}
                description={removalText(index, folder)}
                confirmLabel="Delete folder"
                destructive
                onConfirm={() => remove.mutateAsync().catch(() => undefined)}
            />
        </div>
    );
}

export function DatasetsRoot({
    datasets,
    index,
    onSelect,
    onNewDataset,
}: {
    datasets: DatasetSummary[];
    index: FolderIndex;
    onSelect: (item: ItemRef) => void;
    onNewDataset: () => void;
}) {
    const models = new Set(datasets.flatMap((dataset) => dataset.models));
    const sql = datasets.filter((dataset) => dataset.mode === "sql").length;
    return (
        <div className={`${FILL} gap-6`}>
            <header className="flex items-start justify-between gap-6">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h2 className="text-2xl font-semibold">Datasets</h2>
                    <p className="text-muted-foreground">
                        Saved queries that turn one or more sources into input and label rows.
                        Models train on a saved version of one.
                    </p>
                </div>
                <Button className="shrink-0" onClick={onNewDataset}>
                    <IconPlus />
                    New dataset
                </Button>
            </header>
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Datasets" value={count(datasets.length)} />
                <Stat label="Folders" value={count(index.byId.size)} />
                <Stat label="Written in SQL" value={count(sql)} />
                <Stat label="Models using them" value={count(models.size)} />
            </div>
            <FolderContents
                index={index}
                folderId={null}
                onSelect={onSelect}
                empty={
                    <p className="text-muted-foreground">
                        No datasets yet. Use New dataset above to make one from your sources.
                    </p>
                }
            />
        </div>
    );
}
