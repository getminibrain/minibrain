import { useRouter } from "@tanstack/react-router";
import {
    Button,
    ColumnResizer,
    type ColumnSizing,
    HeaderTip,
    SearchInput,
    SortButton,
    cn,
    useColumnSizing,
    useToast,
} from "obp-ui";
import {
    type KeyboardEvent,
    type ReactNode,
    type RefObject,
    useLayoutEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import { useAllModels } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import type { HealthAction } from "~/components/models/HealthStatus";
import { useCan } from "~/lib/access";
import { plural } from "~/lib/format";
import { modelVersionHref } from "~/lib/modelLinks";
import { type ModelsSearch, useModelsSearch } from "~/lib/modelsSearch";
import { retryTeardown } from "~/lib/teardown";
import { DeleteModelsDialog } from "../DeleteModelsDialog";
import { DuplicateModelDialog } from "../DuplicateModelDialog";
import { ModelsEmpty } from "../ModelsEmpty";
import { SwitchBaseDialog } from "../SwitchBaseDialog";
import {
    ConfirmAction,
    type Confirmation,
    EditModelDialog,
    cancelJob,
    useModelsRefresh,
} from "../dialogs";
import type { Entry } from "../entries";
import { useHealthActions } from "../healthActions";
import { DeployRowsDialog } from "./DeployRowsDialog";
import { DeployVersionFromList, type VersionToDeploy } from "./DeployVersionFromList";
import { MissingBases } from "./MissingBases";
import { QuickLook } from "./QuickLook";
import { FilterChips, ViewOptions } from "./ViewOptions";
import { deleteEntries, deployRows, retryDownload } from "./actions";
import {
    COLUMNS,
    type Column,
    DEFAULT_COLUMNS,
    DEFAULT_SORT,
    type Filters,
    HEADER_SORTS,
    type KindKey,
    MODEL_DESCRIPTION,
    NO_FILTERS,
    SIZED_COLUMNS,
    STATUS_DESCRIPTION,
    type Sized,
    type SortKey,
    activeCount,
    filterSearch,
    fitTable,
    passes,
    readFilters,
    readSort,
    sortModels,
} from "./filters";
import {
    type ListModel,
    attention,
    childCount,
    childHits,
    listModels,
    matchesText,
    shownVersions,
    variantKey,
    variantMatches,
    versionKey,
    versionMatches,
} from "./model";
import { type Handlers, ROW_GRID, type RowProps } from "./rowParts";
import { ModelLine, MoreLine, SkeletonModelRows, VariantLine, VersionLine } from "./rows";
import { CompareDialog, SelectionBar, pickedVariants, pickedVersions } from "./selection";

type Line =
    | { key: string; type: "model"; model: ListModel; expanded: boolean }
    | { key: string; type: "version"; model: ListModel; version: ModelVersionRow }
    | { key: string; type: "variant"; model: ListModel; row: ModelRow }
    | { key: string; type: "more"; model: ListModel; shown: number; searching: boolean };
type RowLine = Extract<Line, { type: "model" | "version" | "variant" }>;
type Group = { kind: KindKey; label: string; count: number; lines: Line[] };

const GROUPS: { kind: KindKey; label: string }[] = [
    { kind: "custom", label: "Your models" },
    { kind: "base", label: "Base models" },
];

const EXPANDED_KEY = "minibrain.models.expanded";
const COLUMNS_KEY = "minibrain.models.columns.shown.v2";
const NESTED_KEY = "minibrain.models.showVersions";

function readStored<T>(key: string, fallback: T): T {
    try {
        const raw = window.localStorage.getItem(key);
        return raw ? (JSON.parse(raw) as T) : fallback;
    } catch {
        return fallback;
    }
}

function writeStored(key: string, value: unknown) {
    try {
        window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
        return;
    }
}

function useStored<T>(key: string, fallback: T) {
    const [value, setValue] = useState<T>(() => readStored(key, fallback));
    const save = (next: T) => {
        setValue(next);
        writeStored(key, next);
    };
    return [value, save] as const;
}

function sameColumns(a: Column[], b: Column[]): boolean {
    return a.length === b.length && a.every((id) => b.includes(id));
}

function lineId(key: string): string {
    return `models-line-${key.replace(/[^a-zA-Z0-9_-]/g, "_")}`;
}

function childLines(model: ListModel, text: string): Line[] {
    if (model.kind === "base") {
        const hits = text ? model.variants.filter((row) => variantMatches(row, text)) : [];
        return (hits.length > 0 ? hits : model.variants).map((row) => ({
            key: variantKey(row),
            type: "variant" as const,
            model,
            row,
        }));
    }
    const hits = text ? model.versions.filter((version) => versionMatches(version, text)) : [];
    const searching = hits.length > 0;
    const shown = searching ? hits : shownVersions(model);
    const lines: Line[] = shown.map((version) => ({
        key: versionKey(model.key, version.number),
        type: "version",
        model,
        version,
    }));
    if (shown.length < model.versions.length) {
        lines.push({
            key: `${model.key}:more`,
            type: "more",
            model,
            shown: shown.length,
            searching,
        });
    }
    return lines;
}

function defaultExpanded(model: ListModel): boolean {
    if (model.kind === "base") {
        return model.variants.some((row) => row.update_available);
    }
    return attention(model);
}

function buildLines(
    models: ListModel[],
    text: string,
    stored: Record<string, boolean>,
    searchToggles: Record<string, boolean>,
    nested: boolean,
): Line[] {
    return models.flatMap((model): Line[] => {
        const searching = childHits(model, text) > 0;
        const expanded =
            nested &&
            childCount(model) > 0 &&
            (searching
                ? (searchToggles[model.id] ?? true)
                : (stored[model.id] ?? defaultExpanded(model)));
        const row: Line = { key: model.id, type: "model", model, expanded };
        return expanded ? [row, ...childLines(model, searching ? text : "")] : [row];
    });
}

function GroupBand({ group }: { group: Group }) {
    return (
        <h2
            id={`models-group-${group.kind}`}
            className="sticky top-9 z-[12] col-span-full -mt-px flex h-8 min-w-0 items-center gap-1.5 border-y bg-card px-4 text-sm text-muted-foreground"
        >
            <span className="font-medium">{group.label}</span>
            <span className="font-normal text-faint tabular-nums">{group.count}</span>
        </h2>
    );
}

const WIDTHS_KEY = "minibrain.models.columns";

function HeaderCell({
    id,
    label,
    sizing,
    children,
}: {
    id: Sized;
    label: string;
    sizing: ColumnSizing;
    children: ReactNode;
}) {
    const handle = sizing.handle(id, label);
    return (
        <span data-column={id} className="relative flex h-full items-center whitespace-nowrap">
            {children}
            {handle && <ColumnResizer {...handle} className="-right-2" />}
        </span>
    );
}

function HeaderLabel({
    id,
    label,
    description,
    sort,
    onSort,
}: {
    id: keyof typeof HEADER_SORTS;
    label: string;
    description: string;
    sort: SortKey;
    onSort: (value: SortKey) => void;
}) {
    const header = HEADER_SORTS[id];
    if (!header) {
        return <HeaderTip description={description}>{label}</HeaderTip>;
    }
    const active = sort === header.key;
    return (
        <HeaderTip description={description}>
            <SortButton
                direction={active && header.direction}
                onClick={() => onSort(active ? DEFAULT_SORT : header.key)}
            >
                {label}
            </SortButton>
        </HeaderTip>
    );
}

function FilterChipsRow(props: Parameters<typeof FilterChips>[0]) {
    const chips = <FilterChips {...props} />;
    return <div className="flex min-w-0 flex-wrap items-center gap-2 empty:hidden">{chips}</div>;
}

export function ModelsSearchBox() {
    const { search, update } = useModelsSearch("/models");
    return (
        <SearchInput
            aria-label="Search models, versions and variants"
            placeholder="Search"
            value={search.q ?? ""}
            onValueChange={(value) => update({ q: value })}
            className="w-64 shrink-0"
        />
    );
}

export function ModelsList() {
    const router = useRouter();
    const can = useCan();
    const refresh = useModelsRefresh();
    const toast = useToast();
    const retried = (title: string, started: Promise<unknown>) => {
        started
            .catch((error: unknown) =>
                toast({
                    title,
                    description: error instanceof Error ? error.message : String(error),
                    tone: "destructive",
                }),
            )
            .finally(refresh);
    };
    const all = useAllModels();
    const { search, update } = useModelsSearch("/models");
    const rows = all.data ?? [];
    const models = useMemo(() => listModels(rows), [rows]);
    const [expanded, setExpanded] = useStored<Record<string, boolean>>(EXPANDED_KEY, {});
    const [nested, setNested] = useStored<boolean>(NESTED_KEY, false);
    const [columns, setColumns] = useStored<Column[]>(COLUMNS_KEY, DEFAULT_COLUMNS);
    const [toggled, setToggled] = useState<{ q: string; open: Record<string, boolean> }>({
        q: "",
        open: {},
    });
    const [selection, setSelection] = useState<string[]>([]);
    const [focusKey, setFocusKey] = useState<string | null>(null);
    const [peek, setPeek] = useState<string | null>(null);
    const [compared, setCompared] = useState<{
        model: ListModel;
        numbers: [number, number];
    } | null>(null);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const [deleting, setDeleting] = useState<Entry[] | null>(null);
    const [deploying, setDeploying] = useState<ModelRow[] | null>(null);
    const [deployingVersion, setDeployingVersion] = useState<VersionToDeploy | null>(null);
    const [editing, setEditing] = useState<ModelRow | null>(null);
    const [duplicating, setDuplicating] = useState<ModelRow | null>(null);
    const [switching, setSwitching] = useState<{ row: ModelRow; preferred: string | null } | null>(
        null,
    );
    const healthRun = useRef<Handlers["health"] | null>(null);
    const filters = readFilters(search);
    const sort = readSort(search);
    const table = useRef<HTMLDivElement>(null);
    const chosenColumns = COLUMNS.map((column) => column.id).filter((id) => columns.includes(id));
    const sizing = useColumnSizing({
        columns: SIZED_COLUMNS,
        storageKey: WIDTHS_KEY,
        fitKey: `${chosenColumns.join(",")}|${models.length}|${all.isLoading}`,
    });
    const tableLayout = fitTable(chosenColumns, useWidthInRem(table), sizing.width);
    const shownColumns = tableLayout.columns;
    const text = (search.q ?? "").trim().toLowerCase();
    const searchToggles = toggled.q === text ? toggled.open : {};
    const setFilters = (next: Filters) => update(filterSearch(next));
    const pool = useMemo(() => models.filter((model) => matchesText(model, text)), [models, text]);
    const groups = GROUPS.map((group): Group => {
        const members = sortModels(
            pool.filter((model) => model.kind === group.kind && passes(model, filters)),
            sort,
        );
        return {
            ...group,
            count: members.length,
            lines: buildLines(members, text, expanded, searchToggles, nested),
        };
    }).filter((group) => group.count > 0);
    const lines = groups.flatMap((group) => group.lines);
    const rowLines = lines.filter((line): line is RowLine => line.type !== "more");
    const activeKey = rowLines.some((line) => line.key === focusKey) ? focusKey : rowLines[0]?.key;
    const visible = new Set(rowLines.map((line) => line.key));
    const picked = selection.filter((key) => visible.has(key));
    const versions = pickedVersions(models, picked);
    const variants = pickedVariants(models, picked);
    const clear = () => setSelection([]);
    const peekModel = models.find((model) => model.id === peek) ?? null;
    const done = async () => {
        clear();
        await refresh();
    };
    const confirm = (step: Confirmation) =>
        setConfirmation({
            ...step,
            run: async () => {
                try {
                    await step.run();
                } finally {
                    await done();
                }
            },
        });
    const on: Handlers = {
        open: (href) => router.history.push(href),
        peek: (model) => {
            setPeek(model.id);
            focusLine(model.id);
        },
        makeLive: (model, version) =>
            setDeployingVersion({ row: model.row, number: version.number }),
        compare: (model, numbers) => setCompared({ model, numbers }),
        edit: setEditing,
        duplicate: setDuplicating,
        switchBase: (row, preferred) => setSwitching({ row, preferred }),
        createFrom: (row) => router.history.push(`/models/new?base=${encodeURIComponent(row.key)}`),
        deploy: setDeploying,
        undeploy: (chosen) =>
            confirm({
                title:
                    chosen.length === 1
                        ? `Undeploy ${chosen[0].name}?`
                        : `Undeploy ${plural(chosen.length, "variant")}?`,
                description: (
                    <p>
                        {`Requests to ${chosen.map((row) => row.key).join(", ")} stop being answered; versions, keys and files stay.`}
                    </p>
                ),
                confirmLabel: "Undeploy",
                destructive: true,
                run: () => deployRows(chosen, false),
            }),
        remove: setDeleting,
        health: (row, action) => healthRun.current?.(row, action),
        retryTeardown: (row) => retried("Retry failed", retryTeardown(row)),
        retryDownload: (row) => retried("Download retry failed", retryDownload(row)),
        cancelTransfer: (row) =>
            confirm({
                title: `Cancel ${row.activity.label.toLowerCase()}?`,
                description: <p>Files already validated are kept, so a retry resumes.</p>,
                confirmLabel: "Cancel transfer",
                destructive: true,
                run: () => cancelJob(row.activity.job_id ?? 0),
            }),
    };
    const health = useHealthActions({
        refresh,
        confirm: setConfirmation,
        remove: (row) =>
            setDeleting([{ key: `${row.kind}:${row.key}`, model: row, version: null }]),
    });
    healthRun.current = health.run as (row: ModelRow, action: HealthAction) => void;
    const select = (key: string, value: boolean) =>
        setSelection(value ? [...new Set([...picked, key])] : picked.filter((k) => k !== key));
    const toggle = (line: Extract<Line, { type: "model" }>) => {
        const next = !line.expanded;
        if (!next) {
            const children = new Set(childLines(line.model, "").map((child) => child.key));
            setSelection(picked.filter((key) => !children.has(key)));
        }
        if (childHits(line.model, text) > 0) {
            setToggled({ q: text, open: { ...searchToggles, [line.model.id]: next } });
        } else {
            setExpanded({ ...expanded, [line.model.id]: next });
        }
    };
    function focusLine(key: string | undefined) {
        if (!key) {
            return;
        }
        setFocusKey(key);
        requestAnimationFrame(() => document.getElementById(lineId(key))?.focus());
    }
    const hrefOfLine = (line: RowLine) => {
        if (line.type === "version") {
            return modelVersionHref(line.model.key, line.version.number);
        }
        if (line.type === "variant") {
            return `/models/${encodeURIComponent(line.row.key)}`;
        }
        return `/models/${encodeURIComponent(line.model.row.key)}`;
    };
    const selectable = (line: RowLine) =>
        line.type === "version" || (line.type === "variant" && can.build);
    const onKey = (line: RowLine) => (event: KeyboardEvent<HTMLLIElement>) => {
        if (event.target !== event.currentTarget) {
            return;
        }
        const index = rowLines.findIndex((row) => row.key === line.key);
        const keys: Record<string, () => void> = {
            ArrowDown: () => focusLine(rowLines[index + 1]?.key),
            ArrowUp: () => focusLine(rowLines[index - 1]?.key),
            Home: () => focusLine(rowLines[0]?.key),
            End: () => focusLine(rowLines.at(-1)?.key),
            Enter: () => on.open(hrefOfLine(line)),
            Escape: () => setPeek(null),
            " ": () => {
                if (line.type === "model") {
                    setPeek(peek === line.model.id ? null : line.model.id);
                } else if (selectable(line)) {
                    select(line.key, !picked.includes(line.key));
                }
            },
            ArrowRight: () => {
                if (line.type !== "model") {
                    return;
                }
                if (line.expanded) {
                    focusLine(rowLines[index + 1]?.key);
                } else if (nested && childCount(line.model) > 0) {
                    toggle(line);
                }
            },
            ArrowLeft: () => {
                if (line.type === "model" && line.expanded) {
                    toggle(line);
                } else if (line.type !== "model") {
                    focusLine(line.model.id);
                }
            },
        };
        const action = keys[event.key];
        if (action) {
            event.preventDefault();
            action();
        }
    };
    const rowProps = (line: RowLine): RowProps => ({
        id: lineId(line.key),
        nested,
        focused: line.key === activeKey,
        selected: picked.includes(line.key),
        selecting: picked.length > 0,
        selectable: selectable(line),
        peeked: peek !== null && line.type === "model" && line.model.id === peek,
        columns: shownColumns,
        can,
        onFocus: () => {
            setFocusKey(line.key);
            if (peek !== null && line.type === "model") {
                setPeek(line.model.id);
            }
        },
        onKey: onKey(line),
        onSelect: (value) => select(line.key, value),
        open: () => on.open(hrefOfLine(line)),
    });
    const render = (line: Line) => {
        if (line.type === "model") {
            return (
                <ModelLine
                    key={line.key}
                    model={line.model}
                    expanded={line.expanded}
                    onToggle={() => toggle(line)}
                    on={on}
                    {...rowProps(line)}
                />
            );
        }
        if (line.type === "version") {
            return (
                <VersionLine
                    key={line.key}
                    model={line.model}
                    version={line.version}
                    on={on}
                    {...rowProps(line)}
                />
            );
        }
        if (line.type === "variant") {
            return (
                <VariantLine
                    key={line.key}
                    model={line.model}
                    row={line.row}
                    on={on}
                    {...rowProps(line)}
                />
            );
        }
        return (
            <MoreLine
                key={line.key}
                model={line.model}
                shown={line.shown}
                searching={line.searching}
            />
        );
    };
    const toolbar =
        picked.length > 0 ? (
            <SelectionBar
                versions={versions}
                variants={variants}
                on={on}
                can={can}
                onClear={clear}
            />
        ) : (
            <FilterChipsRow models={models} filters={filters} onFilters={setFilters} />
        );
    const empty = rows.length === 0;
    const chooseSort = (value: SortKey) => update({ sort: value === DEFAULT_SORT ? "" : value });
    const viewOptions = (
        <ViewOptions
            pool={pool}
            models={models}
            filters={filters}
            onFilters={setFilters}
            sort={sort}
            onSort={chooseSort}
            onReset={() => {
                update({ ...filterSearch(NO_FILTERS), sort: "" });
                setNested(false);
                setColumns(DEFAULT_COLUMNS);
                sizing.reset();
            }}
            pristine={
                activeCount(filters) === 0 &&
                sort === DEFAULT_SORT &&
                !nested &&
                sameColumns(chosenColumns, DEFAULT_COLUMNS) &&
                !sizing.customized
            }
            nested={nested}
            onNested={(value) => {
                setNested(value);
                if (!value) {
                    clear();
                }
            }}
            columns={chosenColumns}
            crowded={chosenColumns.filter((column) => !shownColumns.includes(column))}
            onColumns={setColumns}
        />
    );
    const body = all.isLoading ? (
        <SkeletonModelRows columns={shownColumns} nested={nested} />
    ) : all.error ? (
        <div className="col-span-full flex min-h-72">
            <SectionError error={all.error} retry={all.refetch} />
        </div>
    ) : empty ? (
        <div className="col-span-full flex min-h-72 flex-col items-center justify-center gap-3 px-4 text-center">
            <ModelsEmpty />
        </div>
    ) : groups.length === 0 ? (
        <div className="col-span-full flex min-h-40 flex-wrap items-center justify-center gap-3 text-muted-foreground">
            No models, versions or variants match.
            <Button variant="outline" onClick={() => update(clearedSearch())}>
                Clear filters
            </Button>
        </div>
    ) : (
        groups.map((group) => (
            <section
                key={group.kind}
                aria-labelledby={`models-group-${group.kind}`}
                className="col-span-full grid grid-cols-subgrid"
            >
                <GroupBand group={group} />
                <ul
                    aria-labelledby={`models-group-${group.kind}`}
                    className="col-span-full grid grid-cols-subgrid divide-y"
                >
                    {group.lines.map(render)}
                </ul>
            </section>
        ))
    );
    return (
        <div className="flex flex-col gap-3">
            {toolbar}
            <MissingBases rows={rows} refresh={refresh} />
            <div
                ref={(node) => {
                    table.current = node;
                    sizing.tableRef(node);
                }}
                aria-busy={all.isLoading}
                className="grid gap-x-3 overflow-x-auto rounded-lg border bg-card lg:overflow-x-clip"
                style={{ gridTemplateColumns: tableLayout.template }}
            >
                <div
                    data-resize-row=""
                    className={cn(
                        ROW_GRID,
                        "sticky top-0 z-[15] h-10 border-b bg-table-head font-medium text-muted-foreground",
                    )}
                >
                    <HeaderCell id="model" label="Model" sizing={sizing}>
                        <span className={nested ? "pl-8" : undefined}>
                            <HeaderLabel
                                id="model"
                                label="Model"
                                description={MODEL_DESCRIPTION}
                                sort={sort}
                                onSort={chooseSort}
                            />
                        </span>
                    </HeaderCell>
                    {COLUMNS.filter((column) => shownColumns.includes(column.id)).map((column) => (
                        <HeaderCell
                            key={column.id}
                            id={column.id}
                            label={column.label}
                            sizing={sizing}
                        >
                            <HeaderLabel
                                id={column.id}
                                label={column.label}
                                description={column.description}
                                sort={sort}
                                onSort={chooseSort}
                            />
                        </HeaderCell>
                    ))}
                    <HeaderCell id="status" label="Status" sizing={sizing}>
                        <HeaderTip description={STATUS_DESCRIPTION}>Status</HeaderTip>
                    </HeaderCell>
                    <span className="flex justify-end">{viewOptions}</span>
                </div>
                {body}
            </div>
            <QuickLook
                model={peekModel}
                on={on}
                can={can}
                onClose={() => setPeek(null)}
                returnFocus={() => (activeKey ? document.getElementById(lineId(activeKey)) : null)}
            />
            <CompareDialog
                compared={compared}
                on={on}
                can={can}
                onClose={() => setCompared(null)}
            />
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
            <DeleteModelsDialog
                chosen={deleting}
                rows={rows}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDelete={async (cascade, cancelJobs) => {
                    try {
                        await deleteEntries(deleting ?? [], rows, cascade, cancelJobs);
                    } finally {
                        await done();
                    }
                }}
            />
            <DeployRowsDialog
                rows={deploying}
                onOpenChange={(open) => !open && setDeploying(null)}
                after={done}
            />
            <DeployVersionFromList
                chosen={deployingVersion}
                onClose={() => setDeployingVersion(null)}
            />
            <EditModelDialog row={editing} onOpenChange={(open) => !open && setEditing(null)} />
            <DuplicateModelDialog
                row={duplicating}
                onOpenChange={(open) => !open && setDuplicating(null)}
            />
            <SwitchBaseDialog
                row={switching?.row ?? null}
                preferred={switching?.preferred}
                onOpenChange={(open) => !open && setSwitching(null)}
            />
            {health.dialogs}
        </div>
    );
}

function useWidthInRem(element: RefObject<HTMLDivElement | null>): number | null {
    const [width, setWidth] = useState<number | null>(null);
    useLayoutEffect(() => {
        const node = element.current;
        if (!node) {
            return;
        }
        const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
        const observer = new ResizeObserver(() => setWidth(node.clientWidth / rem));
        observer.observe(node);
        return () => observer.disconnect();
    }, [element]);
    return width;
}

function clearedSearch(): ModelsSearch {
    return { q: "", state: "", kind: "", base: "" };
}
