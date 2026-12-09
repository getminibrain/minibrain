import { IconAdjustmentsHorizontal, IconRotate } from "@tabler/icons-react";
import {
    Button,
    CheckboxSelect,
    ClearFilters,
    type ColumnSizing,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuTrigger,
    SearchInput,
    SegmentedTabs,
} from "obp-ui";
import { Fragment, type ReactNode, useState } from "react";
import { useJoinTokens } from "~/api/joinTokenQueries";
import { problemsOfMachine, useProblems } from "~/api/problemQueries";
import { useGateways } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { useCan } from "~/lib/access";
import { count, plural } from "~/lib/format";
import { splitList, useListSearch } from "~/lib/listSearch";
import { useScrollToHash } from "~/lib/scrollToHash";
import { MachineSheet } from "./MachineSheet";
import { ModelTable } from "./ModelView";
import { type GatewayInfo, PoolTable, usePoolSizing } from "./PoolView";
import { type ShownGroup, modelGroups, shownGroups } from "./byModel";
import {
    type MachineFilters,
    type MachineRow,
    ROLES,
    STATUSES,
    acceleratorOf,
    machineRows,
    matches,
    statusOf,
} from "./machines";
import { type InfrastructureInfo, type PoolInfo, useOpenRows } from "./parts";
import { type Sort, nextSort } from "./sorting";

const PATH = "/infrastructure/machines";
const KEYS = ["group", "status", "pool", "role", "accelerator", "q", "machine"] as const;
const MODEL_VIEW = "model";
const GROUPS = [
    { key: "pool", label: "Pool" },
    { key: MODEL_VIEW, label: "Model" },
];

function gatewayKey(gateway: GatewayInfo): string {
    return `gateway/${gateway.host}`;
}

function gatewayMatches(gateway: GatewayInfo, filters: MachineFilters): boolean {
    const text = filters.q.trim().toLowerCase();
    const status = gateway.online ? "online" : "offline";
    return (
        filters.pool.length === 0 &&
        filters.accelerator.length === 0 &&
        (filters.status.length === 0 || filters.status.includes(status)) &&
        (filters.role.length === 0 || filters.role.includes("gateway")) &&
        (text === "" || gateway.host.toLowerCase().includes(text))
    );
}

function options(values: string[]): { value: string; label: string }[] {
    return [...new Set(values)].sort().map((value) => ({ value, label: value }));
}

type Facet = {
    key: string;
    label: string;
    allLabel: string;
    noun: string;
    options: { value: string; label: string; count: number }[];
    value: string[];
    onValueChange: (next: string[]) => void;
};

function filterSections(
    rows: MachineRow[],
    gateways: GatewayInfo[],
    filters: MachineFilters,
    update: (patch: Partial<Record<(typeof KEYS)[number], string>>) => void,
): Facet[] {
    const counted = (
        items: { value: string; label: string }[],
        test: (row: MachineRow, value: string) => boolean,
        extra: (value: string) => number = () => 0,
    ) =>
        items.map((item) => ({
            ...item,
            count: rows.filter((row) => test(row, item.value)).length + extra(item.value),
        }));
    const gatewaysIn = (status: string) =>
        gateways.filter((gateway) => (gateway.online ? "online" : "offline") === status).length;
    return [
        {
            key: "status",
            label: "Status",
            allLabel: "Any status",
            noun: "statuses",
            options: counted(STATUSES, (row, value) => statusOf(row.node) === value, gatewaysIn),
            value: filters.status,
            onValueChange: (next) => update({ status: next.join(",") }),
        },
        {
            key: "pool",
            label: "Pool",
            allLabel: "Any pool",
            noun: "pools",
            options: counted(
                [...new Set(rows.map((row) => row.pool.name))].map((value) => ({
                    value,
                    label: value,
                })),
                (row, value) => row.pool.name === value,
            ),
            value: filters.pool,
            onValueChange: (next) => update({ pool: next.join(",") }),
        },
        {
            key: "role",
            label: "Role",
            allLabel: "Any role",
            noun: "roles",
            options: counted(
                ROLES,
                (row, value) => row.node.roles.includes(value),
                (value) => (value === "gateway" ? gateways.length : 0),
            ).filter((item) => item.count > 0 || filters.role.includes(item.value)),
            value: filters.role,
            onValueChange: (next) => update({ role: next.join(",") }),
        },
        {
            key: "accelerator",
            label: "Accelerator",
            allLabel: "Any accelerator",
            noun: "accelerators",
            options: counted(
                options(rows.map((row) => acceleratorOf(row.node))),
                (row, value) => acceleratorOf(row.node) === value,
            ),
            value: filters.accelerator,
            onValueChange: (next) => update({ accelerator: next.join(",") }),
        },
    ];
}

function ViewMenu({ sizing }: { sizing: ColumnSizing }) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label="View options">
                    <IconAdjustmentsHorizontal />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel>View</DropdownMenuLabel>
                <DropdownMenuItem disabled={!sizing.customized} onSelect={sizing.reset}>
                    <IconRotate aria-hidden="true" />
                    Reset column widths
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

const UNLISTED_NAMES = 3;

function unlistedParts(rows: MachineRow[], groups: ShownGroup[]): string[] {
    const listed = new Set(
        groups.flatMap(({ places }) =>
            places.flatMap((place) => place.machines.map((machine) => machine.row.node.id)),
        ),
    );
    const unlisted = rows.filter((row) => !listed.has(row.node.id));
    const named = unlisted
        .slice(0, UNLISTED_NAMES)
        .map(
            (row) =>
                `${row.pool.name} on ${row.node.host}, ${row.node.jobs.length > 0 ? "running jobs only" : "idle"}`,
        );
    const rest = unlisted.length - named.length;
    return rest > 0 ? [...named, `${count(rest)} more`] : named;
}

export function MachinesTab({
    pools,
    coordinator,
    info,
    loading,
    error,
    retry,
}: {
    pools: PoolInfo[];
    coordinator: Record<string, string>;
    info: InfrastructureInfo | undefined;
    loading: boolean;
    error?: unknown;
    retry?: () => unknown;
}) {
    const { search, update } = useListSearch(PATH, KEYS);
    const byModel = search.group === MODEL_VIEW;
    const open = useOpenRows();
    const can = useCan();
    const tokens = useJoinTokens({ enabled: can.admin });
    const problems = useProblems({ scope: "infrastructure" }).data;
    const [sort, setSort] = useState<Sort | null>(null);
    useScrollToHash(!loading);
    const filters: MachineFilters = {
        status: splitList(search.status),
        pool: splitList(search.pool),
        role: splitList(search.role),
        accelerator: splitList(search.accelerator),
        q: search.q ?? "",
    };
    const all = machineRows(pools);
    const shown = all.filter((row) => matches(row, filters));
    const gateways = useGateways().data ?? [];
    const standalone = gateways.filter((gateway) => gateway.machine === null);
    const shownGateways = standalone.filter((gateway) => gatewayMatches(gateway, filters));
    const sizing = usePoolSizing(shown, problems, !byModel);
    const groups = byModel ? shownGroups(modelGroups(pools, all), filters) : [];
    const filtering =
        filters.status.length +
            filters.pool.length +
            filters.role.length +
            filters.accelerator.length >
            0 || filters.q !== "";
    const clear = () => update({ status: "", pool: "", role: "", accelerator: "", q: "" });
    const selected = all.find((row) => row.node.id === search.machine) ?? null;
    const selectedGateway =
        standalone.find((gateway) => gatewayKey(gateway) === search.machine) ?? null;
    const openRow = (row: MachineRow) => update({ machine: row.node.id });
    const openGateway = (gateway: GatewayInfo) => update({ machine: gatewayKey(gateway) });
    const unlisted = byModel ? unlistedParts(shown, groups) : [];
    const empty: ReactNode = error ? (
        <SectionError error={error} retry={retry} />
    ) : filtering ? (
        <span className="inline-flex items-center gap-2">
            {byModel ? "No models match these filters." : "No machines match these filters."}
            <Button variant="outline" onClick={clear}>
                Clear filters
            </Button>
        </span>
    ) : byModel ? (
        "No model is deployed."
    ) : (
        "No machines yet."
    );
    return (
        <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2">
                <SearchInput
                    aria-label={byModel ? "Search models and machines" : "Search machines"}
                    placeholder={byModel ? "Search by model or machine" : "Search by machine name"}
                    value={search.q ?? ""}
                    onValueChange={(q) => update({ q })}
                    className="w-full min-w-48 max-w-xs flex-1"
                />
                {filterSections(all, standalone, filters, update).map(({ key, ...facet }) => (
                    <CheckboxSelect key={key} {...facet} />
                ))}
                <ClearFilters shown={filtering} onClear={clear} />
                <span className="text-sm tabular-nums text-muted-foreground">
                    {`${count(shown.length + shownGateways.length)} of ${plural(all.length + standalone.length, "machine")}`}
                </span>
                <span className="ml-auto flex items-center gap-2">
                    <span className="text-muted-foreground">Group by</span>
                    <SegmentedTabs
                        size="sm"
                        tabs={GROUPS}
                        active={byModel ? MODEL_VIEW : "pool"}
                        onSelect={(key) => update({ group: key === MODEL_VIEW ? key : "" })}
                    />
                </span>
            </div>
            <div className="overflow-x-auto rounded-md border bg-card">
                {byModel ? (
                    <ModelTable
                        groups={groups}
                        problems={problems}
                        open={open}
                        loading={loading}
                        empty={empty}
                        onOpen={openRow}
                    />
                ) : (
                    <PoolTable
                        pools={pools}
                        shown={shown}
                        gateways={shownGateways}
                        onOpenGateway={openGateway}
                        problems={problems}
                        admin={can.admin}
                        tokens={tokens.data}
                        sort={sort}
                        onSort={(key) => setSort((current) => nextSort(current, key))}
                        open={open}
                        onOpen={openRow}
                        sizing={sizing}
                        loading={loading}
                        empty={empty}
                        menu={<ViewMenu sizing={sizing} />}
                    />
                )}
                {unlisted.length > 0 && (
                    <p className="border-t px-3 py-2 text-sm text-muted-foreground">
                        {"Not listed because nothing is deployed there: "}
                        {unlisted.map((part, index) => (
                            <Fragment key={part}>
                                {index > 0 && " · "}
                                <button
                                    type="button"
                                    className="text-primary hover:underline"
                                    onClick={() => update({ group: "" })}
                                >
                                    {part}
                                </button>
                            </Fragment>
                        ))}
                    </p>
                )}
            </div>
            <MachineSheet
                row={selected}
                gateway={selectedGateway}
                gateways={gateways}
                coordinator={coordinator}
                info={info}
                problems={selected ? problemsOfMachine(problems, selected.node.id) : []}
                onClose={() => update({ machine: "" })}
            />
        </div>
    );
}
