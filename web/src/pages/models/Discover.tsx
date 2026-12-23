import { IconArrowsSort, IconCloudOff, IconX } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import {
    Badge,
    Button,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    DataGrid,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    FilterCount,
    InfoTip,
    Link,
    SearchInput,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import {
    type ReactNode,
    memo,
    useCallback,
    useId,
    useLayoutEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type { CatalogEntry } from "~/api/client";
import { useCatalog } from "~/api/queries";
import { QueryError } from "~/components/ErrorState";
import { StatusText } from "~/components/models/StatusText";
import { type ModelsSearch, discoverModelHref } from "~/lib/modelsSearch";
import {
    CLEARED,
    type Filters as DiscoverFilters,
    FilterPanel,
    Option,
    activeFilters,
    latestOnly,
    latestPatch,
    matches,
    readFilters,
    runsHerePatch,
} from "./DiscoverFilters";
import { useModelsRefresh } from "./dialogs";
import { AccessSteps, type Actions, EntryRowActions, offlineReason } from "./discoverActions";
import { COLUMNS_KEY, DiscoverSkeleton, HIDDEN_COLUMNS, columns } from "./discoverColumns";
import { RUNS_HERE_INFO, type RunsHere, useRunsHere } from "./runsHere";

function recommendedOrder(entry: CatalogEntry, runsHere: RunsHere): number[] {
    return [
        runsHere(entry) ? 0 : 1,
        entry.recommended ? 0 : 1,
        entry.superseded_by ? 1 : 0,
        -entry.popularity,
    ];
}

function byRecommended(left: CatalogEntry, right: CatalogEntry, runsHere: RunsHere): number {
    const a = recommendedOrder(left, runsHere);
    const b = recommendedOrder(right, runsHere);
    const index = a.findIndex((value, position) => value !== b[position]);
    return index < 0 ? 0 : a[index] - b[index];
}

function smallest(entry: CatalogEntry): number {
    return Math.min(...entry.variants.map((variant) => variant.size_bytes ?? Number.MAX_VALUE));
}

const SORTS: Record<
    string,
    { label: string; compare: (a: CatalogEntry, b: CatalogEntry, runsHere: RunsHere) => number }
> = {
    recommended: { label: "Recommended", compare: byRecommended },
    popular: { label: "Most popular", compare: (a, b) => b.popularity - a.popularity },
    newest: {
        label: "Newest",
        compare: (a, b) => (b.released ?? "").localeCompare(a.released ?? ""),
    },
    small: { label: "Smallest first", compare: (a, b) => smallest(a) - smallest(b) },
    large: { label: "Largest first", compare: (a, b) => smallest(b) - smallest(a) },
    name: { label: "Name", compare: (a, b) => a.name.localeCompare(b.name) },
};

function SortSelect({ value, onSort }: { value: string; onSort: (value: string) => void }) {
    return (
        <Select value={value} onValueChange={(next) => onSort(String(next))}>
            <SelectTrigger aria-label="Sort models" className="w-44">
                <IconArrowsSort aria-hidden="true" className="size-4 text-muted-foreground" />
                <SelectValue className="flex-1 text-left" />
            </SelectTrigger>
            <SelectContent>
                {Object.entries(SORTS).map(([key, sort]) => (
                    <SelectItem key={key} value={key}>
                        {sort.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export function discoverHref(entry: CatalogEntry, pool?: string): string {
    return discoverModelHref(entry.id, { pool });
}

export const COMPARE_MAX = 6;

export function compareHref(ids: string[], pool?: string, onlyDifferences = false): string {
    const parts = [`ids=${ids.map(encodeURIComponent).join(",")}`];
    if (onlyDifferences) {
        parts.push("only=differences");
    }
    if (pool) {
        parts.push(`pool=${encodeURIComponent(pool)}`);
    }
    return `/discover/compare?${parts.join("&")}`;
}

function compareHint(count: number): ReactNode {
    if (count < 2) {
        return (
            <span className="text-sm text-muted-foreground">
                Select at least 2 models to compare.
            </span>
        );
    }
    if (count > COMPARE_MAX) {
        return (
            <StatusText tone="warning" className="text-sm whitespace-normal">
                {`Compare takes up to ${COMPARE_MAX} models; deselect ${count - COMPARE_MAX}.`}
            </StatusText>
        );
    }
    return null;
}

function SelectionBar({
    count,
    onCompare,
    onClear,
    className,
}: {
    count: number;
    onCompare: () => void;
    onClear: () => void;
    className?: string;
}) {
    const hintId = useId();
    const hint = compareHint(count);
    return (
        <div className={cn("flex flex-wrap items-center gap-2", className)}>
            <span className="font-medium tabular-nums">{`${count} selected`}</span>
            <Button variant="outline" onClick={onClear}>
                <IconX />
                Clear selection
            </Button>
            <div className="ml-auto flex flex-wrap items-center gap-2">
                {hint && <span id={hintId}>{hint}</span>}
                <Button
                    disabled={hint !== null}
                    onClick={onCompare}
                    aria-describedby={hint ? hintId : undefined}
                >
                    Compare
                </Button>
            </div>
        </div>
    );
}

function idList(value: string | undefined): string[] {
    return value ? value.split(",").filter(Boolean) : [];
}

function entryId(entry: CatalogEntry): string {
    return entry.id;
}

function entryLabel(entry: CatalogEntry): string {
    return `${entry.name} by ${entry.provider}`;
}

function useListedSearch(search: ModelsSearch): ModelsSearch {
    const { selected: _, ...rest } = search;
    const key = JSON.stringify(rest);
    return useMemo(() => JSON.parse(key) as ModelsSearch, [key]);
}

function OfflineMark({ reason }: { reason: string }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Badge variant="neutral" tabIndex={0} className="cursor-default">
                    <IconCloudOff aria-hidden="true" />
                    Offline
                </Badge>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">{reason}</TooltipContent>
        </Tooltip>
    );
}

const Filters = memo(function Filters({
    entries,
    filters,
    update,
    runsHere,
}: {
    entries: CatalogEntry[];
    filters: DiscoverFilters;
    update: (patch: ModelsSearch) => void;
    runsHere: RunsHere;
}) {
    const toggles = (
        <>
            <Option
                checked={filters.runs !== null}
                onChange={(checked) => update(runsHerePatch(checked))}
                count={
                    entries.filter((entry) => matches(entry, filters, "runs") && runsHere(entry))
                        .length
                }
            >
                Fits your compute
                <InfoTip label="What fits your compute means">{RUNS_HERE_INFO}</InfoTip>
            </Option>
            <Option
                checked={latestOnly(filters)}
                onChange={(checked) => update(latestPatch(checked))}
                count={
                    entries.filter(
                        (entry) => matches(entry, filters, "latest") && !entry.superseded_by,
                    ).length
                }
            >
                Latest generation only
            </Option>
        </>
    );
    return <FilterPanel entries={entries} filters={filters} update={update} toggles={toggles} />;
});

export function Discover({
    search,
    update,
    onOpen,
    onImport,
}: {
    search: ModelsSearch;
    update: (patch: ModelsSearch) => void;
    onOpen: (id: string) => void;
    onImport: () => void;
}) {
    const router = useRouter();
    const refresh = useModelsRefresh();
    const catalog = useCatalog(search.pool);
    const [filtersOpen, setFiltersOpen] = useState(false);
    const data = catalog.data;
    const runsHere = useRunsHere(data);
    const opener = useRef(onOpen);
    useLayoutEffect(() => {
        opener.current = onOpen;
    });
    const on: Actions = useMemo(
        () => ({
            requirements: (entry) => opener.current(entry.id),
            open: (path) => router.history.push(path),
            refresh,
            online: data?.online !== false,
            offline: offlineReason(data),
            tokenConfigured: Boolean(data?.token_configured),
        }),
        [router, refresh, data],
    );
    const names = useMemo(
        () => new Map((data?.entries ?? []).map((entry) => [entry.id, entry.name])),
        [data?.entries],
    );
    const poolName = data?.pool ?? "local";
    const tableColumns = useMemo(() => columns(names, poolName), [names, poolName]);
    const selected = useMemo(() => idList(search.selected), [search.selected]);
    const listed = useListedSearch(search);
    const filters = useMemo(() => readFilters(listed, runsHere), [listed, runsHere]);
    const sort = SORTS[listed.sort ?? ""] ? (listed.sort ?? "recommended") : "recommended";
    const visible = useMemo(
        () =>
            (data?.entries ?? [])
                .filter((entry) => matches(entry, filters))
                .sort((left, right) => SORTS[sort].compare(left, right, runsHere)),
        [data?.entries, filters, sort, runsHere],
    );
    const select = useCallback((ids: string[]) => update({ selected: ids.join(",") }), [update]);
    const openEntry = useCallback((entry: CatalogEntry) => opener.current(entry.id), []);
    const rowActions = useCallback(
        (entry: CatalogEntry) => <EntryRowActions entry={entry} on={on} />,
        [on],
    );
    if (catalog.isLoading) {
        return <DiscoverSkeleton columns={tableColumns} search={search} update={update} />;
    }
    if (catalog.error || !data) {
        return <QueryError heading="h2" error={catalog.error} retry={catalog.refetch} />;
    }
    const needsAccess = filters.access.includes("needs-access");
    const active = activeFilters(filters);
    const selecting = selected.length > 0;
    const panel = (
        <Filters entries={data.entries} filters={filters} update={update} runsHere={runsHere} />
    );
    const empty: ReactNode = (
        <div className="flex flex-wrap items-center gap-2">
            <p className="text-muted-foreground">No supported models match these filters.</p>
            {(active > 0 || filters.q) && (
                <Button variant="outline" size="sm" onClick={() => update(CLEARED)}>
                    Clear filters
                </Button>
            )}
        </div>
    );
    return (
        <div className="flex flex-col gap-3">
            <div className="flex items-start gap-4">
                <aside className="sticky top-4 hidden max-h-[calc(100dvh-2rem)] w-60 shrink-0 overflow-y-auto min-[1400px]:block">
                    {panel}
                </aside>
                <div className="flex min-w-0 flex-1 flex-col gap-3">
                    <div className="grid">
                        <div
                            className={cn(
                                "col-start-1 row-start-1 flex flex-wrap items-center gap-2",
                                selecting && "invisible",
                            )}
                        >
                            <SearchInput
                                aria-label="Search supported models"
                                placeholder="Search supported models"
                                value={search.q ?? ""}
                                onValueChange={(q) => update({ q })}
                                className="w-64"
                            />
                            <Button
                                variant="outline"
                                className="w-28 min-[1400px]:hidden"
                                onClick={() => setFiltersOpen(true)}
                            >
                                {active > 0 ? `Filters (${active})` : "Filters"}
                            </Button>
                            <FilterCount
                                shown={visible.length}
                                total={data.entries.length}
                                noun="model"
                            />
                            {data.online === false && <OfflineMark reason={on.offline} />}
                            <div className="ml-auto">
                                <SortSelect
                                    value={sort}
                                    onSort={(next) =>
                                        update({ sort: next === "recommended" ? "" : next })
                                    }
                                />
                            </div>
                        </div>
                        <SelectionBar
                            className={cn("col-start-1 row-start-1", !selecting && "invisible")}
                            count={selected.length}
                            onCompare={() =>
                                router.history.push(compareHref(selected, search.pool))
                            }
                            onClear={() => select([])}
                        />
                    </div>
                    <DataGrid
                        columns={tableColumns}
                        rows={visible}
                        getRowId={entryId}
                        storageKey={COLUMNS_KEY}
                        onOpen={openEntry}
                        columnPicker
                        hiddenColumns={HIDDEN_COLUMNS}
                        rowLabel={entryLabel}
                        selectedIds={selected}
                        onSelectedIdsChange={select}
                        rowActions={rowActions}
                        empty={empty}
                        minWidth="min-w-[840px]"
                    />
                    {needsAccess && (
                        <Collapsible className="flex flex-col gap-2 rounded-md border px-3 py-2">
                            <CollapsibleTrigger className="self-start">
                                Some models need publisher access
                            </CollapsibleTrigger>
                            <CollapsibleContent>
                                <AccessSteps catalog={data} />
                            </CollapsibleContent>
                        </Collapsible>
                    )}
                    <p className="text-sm text-muted-foreground">
                        Offline?{" "}
                        <button
                            type="button"
                            onClick={onImport}
                            className="text-primary hover:underline"
                        >
                            Import model files
                        </button>
                        .
                    </p>
                </div>
            </div>
            <Dialog open={filtersOpen} onOpenChange={setFiltersOpen}>
                <DialogContent className="max-h-[85vh] overflow-y-auto">
                    <DialogHeader>
                        <DialogTitle>Filters</DialogTitle>
                        <DialogDescription>{`${visible.length} of ${data.entries.length} models match.`}</DialogDescription>
                    </DialogHeader>
                    {panel}
                </DialogContent>
            </Dialog>
            <Link href="/models" className="sr-only">
                Models
            </Link>
        </div>
    );
}
