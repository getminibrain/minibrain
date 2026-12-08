import {
    IconArrowRight,
    IconFolderDown,
    IconFolderPlus,
    IconLayoutGridAdd,
    IconPencil,
    IconTrash,
} from "@tabler/icons-react";
import { useRouter, useRouterState } from "@tanstack/react-router";
import {
    DropdownMenuItem,
    DropdownMenuSeparator,
    SearchInput,
    Tree,
    type TreeNode,
    TreeRowMenu,
    ancestorsOf,
    filterTree,
} from "obp-ui";
import {
    type CSSProperties,
    type KeyboardEvent,
    type ReactNode,
    useEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type { SourceAdded, SourceSummary } from "~/api/client";
import { useDatasetFolders, useFolderRoots } from "~/api/dataQueries";
import { useDatasets, useSources } from "~/api/queries";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, pageFrame } from "~/components/Section";
import { SkeletonDetail, SkeletonTree } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { count, plural } from "~/lib/format";
import { useSearchParam } from "~/lib/listSearch";
import { useResizableWidth } from "~/lib/useResizableWidth";
import { useStoredList } from "~/lib/useStoredList";
import { AddMenu, SourceChoices, useSourceBlocks } from "./AddMenu";
import { type AddKind, AlreadyAddedDialog, addSourceKind, useSourceAdder } from "./AddSource";
import { OldCompareLink, compareParamOf } from "./ComparePage";
import { AddDatabaseDialog, AddS3Dialog } from "./Connected";
import { DatasetDetail } from "./DatasetDetail";
import { EditDatasetPage, NewDatasetPage } from "./DatasetEditPage";
import { DatasetsRoot, FolderDetail } from "./DatasetFolders";
import { DatasetVersionDetail } from "./DatasetVersionDetail";
import { FileDetail } from "./FileDetail";
import { AddFolderDialog } from "./Folders";
import { AddSourceButton, GroupAddButton, GroupDetail } from "./GroupDetail";
import { HttpsDialog } from "./HttpsJson";
import { AddLakehouseDialog } from "./Lakehouse";
import { AddRouteCallsDialog } from "./RouteCalls";
import { SourcesOverview } from "./Sources";
import { type TreeAction, TreeActionDialogs, useRemoveItem } from "./TreeActions";
import {
    DATASETS_GROUP,
    DATA_PATH,
    type ItemRef,
    type SourceGroupId,
    datasetEditHref,
    datasetNamed,
    datasetVersionOf,
    editPageOf,
    folderIndex,
    groupOf,
    itemHref,
    newDatasetHref,
    newDatasetPrefill,
    parseItem,
    siblingNamed,
    sourceRef,
    usesSource,
} from "./catalogue";
import { allBranches, buildTree, searchIndex } from "./explorerTree";
import { folderOf, useMoveItem } from "./folderDialogs";
import { ResizeHandle } from "./parts";

const TREE_WIDTH = { key: "minibrain.data.treeWidth", initial: 288, min: 200, max: 520 };
const DEFAULT_ITEM: ItemRef = DATASETS_GROUP;

const MISSING_TITLE: Record<ItemRef["kind"], string> = {
    group: "Group not found",
    source: "Source not found",
    folder: "Folder not found",
    dataset: "Dataset not found",
};

function Missing({ item }: { item: ItemRef | null }) {
    return (
        <NotFoundState
            heading="h2"
            title={item ? MISSING_TITLE[item.kind] : "Page not found"}
            primary={{ label: "Go to Data", href: DATA_PATH }}
        >
            {item
                ? `No ${item.kind} matches this link. It may have been deleted or moved.`
                : "Nothing on the Data page matches this link."}
        </NotFoundState>
    );
}

function newDatasetSpot(
    prefill: { sources: number[]; folder: number | null },
    sources: SourceSummary[],
): ItemRef {
    if (prefill.folder !== null) {
        return { kind: "folder", id: prefill.folder };
    }
    const only =
        prefill.sources.length === 1
            ? sources.find((row) => row.id === prefill.sources[0])
            : undefined;
    return only ? sourceRef(only) : DATASETS_GROUP;
}

function sourceAt(sources: SourceSummary[], item: ItemRef): SourceSummary | undefined {
    const found =
        item.kind === "source" ? sources.find((source) => source.id === item.id) : undefined;
    return found && item.kind === "source" && groupOf(found.kind).id === item.group
        ? found
        : undefined;
}

export function DataExplorer() {
    const router = useRouter();
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    const searchStr = useRouterState({ select: (state) => state.location.searchStr });
    const queryPage = editPageOf(pathname);
    const requested = parseItem(pathname);
    const version = datasetVersionOf(pathname);
    const oldCompare = compareParamOf(searchStr);
    const unknownPath = requested === null && pathname.replace(/\/+$/, "") !== DATA_PATH;
    const startAdding = useSearchParam("add") !== null;
    const sources = useSources();
    const datasets = useDatasets();
    const folders = useDatasetFolders();
    const move = useMoveItem();
    const width = useResizableWidth(TREE_WIDTH);
    const [query, setQuery] = useState("");
    const [collapsed, setCollapsed] = useStoredList("minibrain.data.collapsed");
    const [adding, setAdding] = useState<AddKind | null>(null);
    const [already, setAlready] = useState<SourceSummary | null>(null);
    const [picked, setPicked] = useState<{ scope: string; ids: string[] }>({
        scope: "",
        ids: [],
    });
    const roots = useFolderRoots();
    const treeBox = useRef<HTMLDivElement>(null);
    const loading = sources.isLoading || datasets.isLoading || folders.isLoading;
    const sourceList = useMemo(() => sources.data ?? [], [sources.data]);
    const datasetList = useMemo(() => datasets.data ?? [], [datasets.data]);
    const folderList = useMemo(() => folders.data ?? [], [folders.data]);
    const prefill = useMemo(() => newDatasetPrefill(searchStr), [searchStr]);
    const selected =
        queryPage?.kind === "new"
            ? newDatasetSpot(prefill, sourceList)
            : (requested ?? DEFAULT_ITEM);
    const selectedKey = itemHref(selected);
    const index = useMemo(() => folderIndex(folderList, datasetList), [folderList, datasetList]);
    const nodes = useMemo(
        () => buildTree(sourceList, datasetList, index),
        [sourceList, datasetList, index],
    );
    const haystacks = useMemo(
        () => searchIndex(sourceList, datasetList, folderList),
        [sourceList, datasetList, folderList],
    );
    const branches = useMemo(() => allBranches(nodes), [nodes]);
    const text = query.trim().toLowerCase();
    const filtered = useMemo(
        () =>
            text
                ? filterTree(nodes, (node) => haystacks.get(node.id)?.includes(text) ?? false)
                : null,
        [nodes, haystacks, text],
    );
    const expanded = branches.filter((id) => !collapsed.includes(id));
    const matches = text
        ? [...haystacks.entries()].filter(
              ([id, value]) => parseItem(id)?.kind !== "group" && value.includes(text),
          ).length
        : 0;

    useEffect(() => {
        const above = ancestorsOf(nodes, selectedKey);
        setCollapsed((current) =>
            above.some((id) => current.includes(id))
                ? current.filter((id) => !above.includes(id))
                : current,
        );
    }, [nodes, selectedKey, setCollapsed]);

    const select = (item: ItemRef) => {
        const href = itemHref(item);
        if (href !== pathname) {
            router.history.push(href);
        }
    };

    const go = (href: string) => router.history.push(href);

    const onSelectKey = (key: string) => {
        const item = parseItem(key);
        if (item) {
            select(item);
        }
    };

    const add = (kind: AddKind) => setAdding(kind);

    const onMove = (id: string, targetId: string) => {
        const item = parseItem(id);
        const into = folderOf(parseItem(targetId));
        if (into !== undefined && (item?.kind === "dataset" || item?.kind === "folder")) {
            move.mutate({ item, into });
        }
    };

    const canDrop = (node: TreeNode, target: TreeNode) => {
        const item = parseItem(node.id);
        const into = folderOf(parseItem(target.id));
        if (into === undefined || (item?.kind !== "dataset" && item?.kind !== "folder")) {
            return false;
        }
        if (item.kind === "dataset") {
            const dataset = datasetList.find((row) => row.slug === item.id);
            return !dataset || !datasetNamed(index.datasets.get(into) ?? [], dataset.name, item.id);
        }
        const folder = index.byId.get(item.id);
        return !folder || !siblingNamed(index, into, folder.name, folder.id);
    };

    const onUploaded = (source: SourceAdded) => {
        if (source.outcome === "existing") {
            setAlready(source);
            return;
        }
        setQuery("");
        router.history.push(
            source.outcome === "created"
                ? newDatasetHref({ sources: [source.id] })
                : itemHref(sourceRef(source)),
        );
    };

    const adder = useSourceAdder(onUploaded);
    const addKind = addSourceKind(adder, add);
    const blocks = useSourceBlocks();
    const can = useCan();
    const pickedIds = picked.scope === selectedKey ? picked.ids : [];
    const pickedSources = sourceList.filter((source) => pickedIds.includes(String(source.id)));
    const [action, setAction] = useState<TreeAction | null>(null);
    const remove = useRemoveItem(selected, select);

    const focusTreeRow = () => {
        window.requestAnimationFrame(() =>
            treeBox.current?.querySelector<HTMLElement>('[role="treeitem"][tabindex="0"]')?.focus(),
        );
    };

    const currentFolder = (): number | null => {
        const id =
            selected.kind === "folder"
                ? selected.id
                : selected.kind === "dataset"
                  ? (datasetList.find((row) => row.slug === selected.id)?.folder_id ?? null)
                  : null;
        return id !== null && index.byId.has(id) ? id : null;
    };

    const newDataset = () => {
        const source = sourceAt(sourceList, selected);
        go(
            source
                ? newDatasetHref({ sources: [source.id] })
                : newDatasetHref({ folder: currentFolder() }),
        );
    };

    const makeFrom = (picked: SourceSummary[]) => {
        setPicked({ scope: "", ids: [] });
        go(newDatasetHref({ sources: picked.map((source) => source.id) }));
    };

    const fromSources = () => {
        if (pickedSources.length > 0) {
            makeFrom(pickedSources);
            return;
        }
        select({ kind: "group", id: "upload" });
    };

    const menuFor = (node: TreeNode): ReactNode => {
        const item = parseItem(node.id);
        if (!item) {
            return null;
        }
        const name = node.textValue ?? (typeof node.label === "string" ? node.label : node.id);
        const label = `Actions for ${name}`;
        const open = (
            <DropdownMenuItem onSelect={() => select(item)}>
                <IconArrowRight />
                Open
            </DropdownMenuItem>
        );
        if (item.kind === "group" && item.id === "datasets") {
            return (
                <TreeRowMenu label={label}>
                    <DropdownMenuItem onSelect={() => go(newDatasetHref())}>
                        <IconLayoutGridAdd />
                        New dataset
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        onSelect={() => setAction({ kind: "new-folder", parentId: null })}
                    >
                        <IconFolderPlus />
                        New folder
                    </DropdownMenuItem>
                </TreeRowMenu>
            );
        }
        if (item.kind === "group") {
            return (
                <TreeRowMenu label={label}>
                    <SourceChoices
                        groups={item.id === "sources" ? undefined : [item.id as SourceGroupId]}
                        blocks={blocks}
                        onPick={addKind}
                    />
                </TreeRowMenu>
            );
        }
        if (item.kind === "folder") {
            const folder = index.byId.get(item.id);
            if (!folder) {
                return null;
            }
            return (
                <TreeRowMenu label={label}>
                    <DropdownMenuItem onSelect={() => go(newDatasetHref({ folder: folder.id }))}>
                        <IconLayoutGridAdd />
                        New dataset
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        onSelect={() => setAction({ kind: "new-folder", parentId: folder.id })}
                    >
                        <IconFolderPlus />
                        New folder
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => setAction({ kind: "rename-folder", folder })}>
                        <IconPencil />
                        Rename
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        onSelect={() =>
                            setAction({
                                kind: "move",
                                target: { item, name: folder.name, from: folder.parent_id },
                            })
                        }
                    >
                        <IconFolderDown />
                        Move to…
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                        variant="destructive"
                        onSelect={() => setAction({ kind: "delete-folder", folder })}
                    >
                        <IconTrash />
                        Delete
                    </DropdownMenuItem>
                </TreeRowMenu>
            );
        }
        if (item.kind === "dataset") {
            const dataset = datasetList.find((row) => row.slug === item.id);
            if (!dataset) {
                return null;
            }
            return (
                <TreeRowMenu label={label}>
                    {open}
                    <DropdownMenuItem onSelect={() => go(datasetEditHref(dataset.slug))}>
                        <IconPencil />
                        Edit dataset
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        onSelect={() =>
                            setAction({
                                kind: "move",
                                target: {
                                    item,
                                    name: dataset.name,
                                    from: dataset.folder_id ?? null,
                                },
                            })
                        }
                    >
                        <IconFolderDown />
                        Move to…
                    </DropdownMenuItem>
                    <DeleteMenuItem
                        blocked={dataset.delete_lock ?? null}
                        onSelect={() => setAction({ kind: "delete-dataset", dataset })}
                    />
                </TreeRowMenu>
            );
        }
        const source = sourceList.find((row) => row.id === item.id);
        if (!source) {
            return null;
        }
        const readers = datasetList.filter((dataset) => usesSource(dataset, source.id)).length;
        return (
            <TreeRowMenu label={label}>
                {open}
                <DropdownMenuItem onSelect={() => go(newDatasetHref({ sources: [source.id] }))}>
                    <IconLayoutGridAdd />
                    New dataset
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => setAction({ kind: "rename-source", source })}>
                    <IconPencil />
                    Rename
                </DropdownMenuItem>
                <DeleteMenuItem
                    blocked={
                        readers > 0
                            ? `Used by ${plural(readers, "dataset")}: delete those first.`
                            : null
                    }
                    onSelect={() => setAction({ kind: "delete-source", source })}
                />
            </TreeRowMenu>
        );
    };

    const focusTree = (event: KeyboardEvent<HTMLInputElement>) => {
        if (event.key === "ArrowDown") {
            const stop = treeBox.current?.querySelector<HTMLElement>(
                '[role="treeitem"][tabindex="0"]',
            );
            if (stop) {
                event.preventDefault();
                stop.focus();
            }
        }
    };

    const listError = sources.error ?? datasets.error ?? folders.error;
    const retryLists = () =>
        Promise.all([sources.refetch(), datasets.refetch(), folders.refetch()]);
    let detail: ReactNode = null;
    let split = false;
    const editing =
        queryPage?.kind === "edit"
            ? datasetList.find((item) => item.slug === queryPage.slug)
            : undefined;
    if (unknownPath) {
        detail = <Missing item={null} />;
    } else if (listError) {
        detail = <QueryError heading="h2" error={listError} retry={retryLists} />;
    } else if (loading) {
        detail = <SkeletonDetail label="Loading data" className="px-6 py-6" />;
    } else if (queryPage?.kind === "new") {
        split = true;
        detail = (
            <NewDatasetPage
                key={searchStr}
                sources={sourceList}
                datasets={datasetList}
                index={index}
                prefill={prefill}
            />
        );
    } else if (queryPage?.kind === "edit") {
        split = Boolean(editing);
        detail = editing ? (
            <EditDatasetPage
                key={editing.slug}
                dataset={editing}
                sources={sourceList}
                index={index}
                focusQuery={prefill.focus === "query"}
            />
        ) : (
            <Missing item={selected} />
        );
    } else {
        if (selected.kind === "group" && selected.id === "datasets") {
            detail = (
                <DatasetsRoot
                    datasets={datasetList}
                    empty={can.build && datasetList.length === 0 && sourceList.length === 0}
                    index={index}
                    onSelect={select}
                    onNewDataset={newDataset}
                />
            );
        } else if (selected.kind === "group" && selected.id === "sources") {
            detail = (
                <SourcesOverview
                    sources={sourceList}
                    datasets={datasetList}
                    onSelect={select}
                    action={
                        can.build && (
                            <AddSourceButton
                                blocks={blocks}
                                busy={adder.pending !== null}
                                onAdd={addKind}
                            />
                        )
                    }
                />
            );
        } else if (selected.kind === "group") {
            detail = (
                <GroupDetail
                    kind={selected.id as SourceGroupId}
                    sources={sourceList}
                    datasets={datasetList}
                    adder={adder}
                    picked={pickedIds}
                    onPick={(ids) => setPicked({ scope: selectedKey, ids })}
                    onMake={makeFrom}
                    onSelect={select}
                    action={
                        can.build && (
                            <GroupAddButton
                                kind={selected.id as SourceGroupId}
                                blocks={blocks}
                                busy={adder.pending !== null}
                                onAdd={addKind}
                            />
                        )
                    }
                />
            );
        } else if (selected.kind === "source") {
            const source = sourceAt(sourceList, selected);
            split = Boolean(source);
            detail = source ? (
                <FileDetail
                    key={selectedKey}
                    source={source}
                    sources={sourceList}
                    datasets={datasetList.filter((dataset) => usesSource(dataset, source.id))}
                    onSelect={select}
                />
            ) : (
                <Missing item={selected} />
            );
        } else if (selected.kind === "folder") {
            const folder = index.byId.get(selected.id);
            detail = folder ? (
                <FolderDetail
                    key={selectedKey}
                    folder={folder}
                    index={index}
                    onSelect={select}
                    onNewDataset={newDataset}
                />
            ) : (
                <Missing item={selected} />
            );
        } else {
            const dataset = datasetList.find((item) => item.slug === selected.id);
            split = Boolean(dataset);
            detail = !dataset ? (
                <Missing item={selected} />
            ) : oldCompare ? (
                <OldCompareLink slug={dataset.slug} ids={oldCompare} />
            ) : version !== null ? (
                <DatasetVersionDetail
                    key={`${selectedKey}@${version}`}
                    dataset={dataset}
                    number={version}
                    index={index}
                />
            ) : (
                <DatasetDetail
                    key={selectedKey}
                    dataset={dataset}
                    sources={sourceList}
                    index={index}
                    onSelect={select}
                />
            );
        }
    }

    if (queryPage) {
        return <div className="@container/data flex min-h-0 flex-1 flex-col">{detail}</div>;
    }

    return (
        <div className="@container/data flex min-h-0 flex-1 flex-col">
            <div className={pageFrame("full")}>
                <PageHeader
                    title="Data"
                    caption="Datasets, the sources their queries read and the models that train on them."
                />
                <ErrorLine error={adder.error} />
                {adder.picker}
            </div>
            <div className="flex min-h-0 flex-1 flex-col overflow-y-auto border-t @3xl:flex-row @3xl:overflow-hidden">
                <aside
                    aria-label="Data catalogue"
                    className="relative flex max-h-80 shrink-0 flex-col border-b @3xl:max-h-none @3xl:w-(--tree-width) @3xl:border-r @3xl:border-b-0"
                    style={
                        {
                            "--tree-width": `${width.width ?? TREE_WIDTH.initial}px`,
                        } as CSSProperties
                    }
                >
                    <div className="flex flex-col gap-1 border-b p-2">
                        <div className="flex items-center gap-1">
                            <SearchInput
                                aria-label="Search data"
                                placeholder="Search…"
                                value={query}
                                onValueChange={setQuery}
                                onKeyDown={focusTree}
                                className="min-w-0 flex-1"
                            />
                            <AddMenu
                                adder={adder}
                                picked={pickedSources.length}
                                onAdd={add}
                                onNewDataset={newDataset}
                                onNewFolder={() =>
                                    setAction({ kind: "new-folder", parentId: currentFolder() })
                                }
                                onFromSources={fromSources}
                                startOpen={startAdding}
                            />
                        </div>
                        {text && (
                            <p
                                className="px-1 text-sm text-muted-foreground tabular-nums"
                                aria-live="polite"
                            >
                                {matches === 0
                                    ? "No matches"
                                    : `${count(matches)} match${matches === 1 ? "" : "es"}`}
                            </p>
                        )}
                        <ErrorLine error={move.error ?? remove.error} />
                    </div>
                    <div ref={treeBox} className="min-h-0 flex-1 overflow-y-auto">
                        {loading ? (
                            <SkeletonTree label="Loading datasets and sources" className="p-1" />
                        ) : listError ? null : (
                            <>
                                <Tree
                                    aria-label="Datasets and sources"
                                    nodes={filtered?.nodes ?? nodes}
                                    selectedId={unknownPath ? null : selectedKey}
                                    onSelect={onSelectKey}
                                    expandedIds={
                                        filtered ? [...expanded, ...filtered.expandedIds] : expanded
                                    }
                                    onExpandedChange={(next) =>
                                        setCollapsed(branches.filter((id) => !next.includes(id)))
                                    }
                                    onMove={onMove}
                                    canDrop={canDrop}
                                    rowActions={menuFor}
                                    empty={
                                        <p className="p-3 text-muted-foreground">
                                            Nothing matches. Search looks in names, column names,
                                            descriptions and tags.
                                        </p>
                                    }
                                />
                                {!text && sourceList.length === 0 && (
                                    <p className="pr-3 pb-3 pl-11 text-muted-foreground">
                                        No sources yet. Use Add to upload a file or read a folder,
                                        bucket or database.
                                    </p>
                                )}
                            </>
                        )}
                    </div>
                    <ResizeHandle label="the list" width={width} className="hidden @3xl:block" />
                </aside>
                <section
                    aria-label="Details"
                    className={
                        split
                            ? "flex min-w-0 flex-1 flex-col @3xl:min-h-0"
                            : "flex min-w-0 flex-1 flex-col px-6 py-6 @3xl:overflow-y-auto"
                    }
                >
                    {detail}
                </section>
            </div>
            <AlreadyAddedDialog
                source={already}
                onOpenChange={(open) => !open && setAlready(null)}
                onOpen={(source) => {
                    setQuery("");
                    select(sourceRef(source));
                }}
            />
            <TreeActionDialogs
                action={action}
                index={index}
                sources={sourceList}
                onClose={() => {
                    setAction(null);
                    focusTreeRow();
                }}
                onSelect={select}
                onRemove={(removal) => remove.mutateAsync(removal)}
            />
            <AddFolderDialog
                open={adding === "folder"}
                roots={roots.data?.roots ?? []}
                onOpenChange={(open) => setAdding(open ? "folder" : null)}
                onAdded={onUploaded}
            />
            <AddS3Dialog
                open={adding === "s3"}
                onOpenChange={(open) => setAdding(open ? "s3" : null)}
                onAdded={onUploaded}
            />
            <AddDatabaseDialog
                open={adding === "database"}
                onOpenChange={(open) => setAdding(open ? "database" : null)}
                onAdded={onUploaded}
            />
            <AddLakehouseDialog
                open={adding === "lakehouse"}
                roots={roots.data?.roots ?? []}
                onOpenChange={(open) => setAdding(open ? "lakehouse" : null)}
                onAdded={onUploaded}
            />
            <HttpsDialog
                open={adding === "https"}
                onOpenChange={(open) => setAdding(open ? "https" : null)}
                onAdded={onUploaded}
            />
            <AddRouteCallsDialog
                open={adding === "route"}
                onOpenChange={(open) => setAdding(open ? "route" : null)}
                onAdded={onUploaded}
            />
        </div>
    );
}
