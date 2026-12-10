import {
    IconChevronRight,
    IconCpu,
    IconDeviceLaptop,
    IconRouter,
    IconServer,
    IconStack2,
    IconSum,
} from "@tabler/icons-react";
import {
    Badge,
    type ColumnSize,
    type ColumnSizing,
    StatusDot,
    Table,
    TableBody,
    TableCell,
    TableFooter,
    TableHead,
    TableHeader,
    TableRow,
    cn,
    useColumnSizing,
} from "obp-ui";
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import type { PoolToken } from "~/api/joinTokenQueries";
import { type Problem, problemsOfMachine } from "~/api/problemQueries";
import type { components } from "~/api/schema";
import { PublisherLogo } from "~/components/PublisherLogo";
import { SkeletonTableRows } from "~/components/Skeletons";
import { count, plural } from "~/lib/format";
import { bytes, exactTime } from "~/lib/time";
import { PoolRowMenu } from "./PoolRowMenu";
import { PoolDescription, UseBadge } from "./PoolUse";
import { hasGpuMemory, versioned } from "./activity";
import {
    Dash,
    FitText,
    MemoryCell,
    RunningChips,
    SortHead,
    StatusCell,
    Tip,
    UsageMeter,
} from "./cells";
import {
    type StatusItem,
    capacityOf,
    cpuOf,
    distinctMachines,
    fleetCpu,
    fleetGpuText,
    fleetRam,
    gpuCount,
    gpuText,
    jobChips,
    machineFacts,
    machineStatuses,
    memoryOf,
    modelChips,
    offlineCapacity,
    poolMemory,
    poolProblems,
    ramOf,
    runningText,
    shareOf,
    systemText,
} from "./fleet";
import { type MachineRow, roleBadge } from "./machines";
import { type NodeInfo, type OpenRows, type PoolInfo, RowToggle, rowEvents } from "./parts";
import { type Sort, type SortKey, sortRows } from "./sorting";

export type GatewayInfo = components["schemas"]["GatewayInfo"];

type Column = ColumnSize & {
    id: SortKey;
    label: string;
    description: string;
    numeric?: boolean;
};

const COLUMNS: Column[] = [
    {
        id: "host",
        label: "Machine",
        description:
            "The machine's name, with its cores and RAM, and what runs on it: coordinator, worker or gateway.",
        width: 216,
        min: 160,
        max: 320,
    },
    {
        id: "status",
        label: "Status",
        description:
            "Online, Offline, Draining or Drained, with its problems such as Version drift.",
        width: 112,
        min: 96,
    },
    {
        id: "gpu",
        label: "GPU",
        description: "The machine's accelerators, or CPU only when it has none.",
        width: 96,
        min: 80,
    },
    {
        id: "memory",
        label: "GPU memory",
        description: "Each GPU's memory in use against its size; amber from 85%, red from 95%.",
        width: 152,
        min: 136,
    },
    {
        id: "cpu",
        label: "CPU",
        description: "The latest CPU load, across every core.",
        width: 96,
        min: 88,
    },
    {
        id: "ram",
        label: "RAM",
        description: "The latest RAM in use against the total.",
        width: 96,
        min: 88,
    },
    {
        id: "running",
        label: "Running",
        description: "The engines and jobs on it now.",
        width: 152,
        min: 152,
        flex: true,
    },
];

const ACTIONS: ColumnSize = { id: "actions", width: 40, min: 40, max: 40 };

const RUNNING_MIN = 152;
const RUNNING_SHARE = 0.16;
const SHARE_FROM = 1100;

const SPAN = COLUMNS.length + 1;
const POOL_LEAD = 2;
const ROW = "h-12";
const BAND = "h-14";
const ICON_BOX = "flex size-8 shrink-0 items-center justify-center rounded-md";
const CELL = "py-1";
const LEADING = "flex min-w-0 items-center gap-2";
const TWO_LINES = "flex min-w-0 flex-col";
const SUBLINE = "min-w-0 truncate text-sm text-muted-foreground";
const WIDTHS_KEY = "minibrain.machines.columns.v3";
const STACKED = 3;

function runningMin(width: number): number {
    if (width < SHARE_FROM) {
        return RUNNING_MIN;
    }
    return Math.max(RUNNING_MIN, Math.round((width * RUNNING_SHARE) / 8) * 8);
}

function useBoxWidth() {
    const [box, setBox] = useState<HTMLElement | null>(null);
    const [width, setWidth] = useState(0);
    useEffect(() => {
        if (!box) {
            return;
        }
        const read = () => setWidth(box.clientWidth);
        read();
        const observer = new ResizeObserver(read);
        observer.observe(box);
        return () => observer.disconnect();
    }, [box]);
    return { width, setBox };
}

export function usePoolSizing(
    rows: MachineRow[],
    problems: Problem[] | undefined,
    fit: boolean,
): ColumnSizing {
    const { width, setBox } = useBoxWidth();
    const running = runningMin(width);
    const columns = useMemo(
        () => [
            ...COLUMNS.map((column) =>
                column.flex ? { ...column, width: running, min: running } : column,
            ),
            ACTIONS,
        ],
        [running],
    );
    const ids = rows.map((row) => row.node.id).join(",");
    const found = (problems ?? []).map((problem) => problem.id).join(",");
    const sizing = useColumnSizing({
        columns,
        storageKey: WIDTHS_KEY,
        fitKey: fit ? `${ids}|${found}|${running}` : undefined,
    });
    const { tableRef } = sizing;
    const observe = useCallback(
        (table: HTMLElement | null) => {
            tableRef(table);
            setBox(table?.parentElement ?? null);
        },
        [tableRef, setBox],
    );
    return { ...sizing, tableRef: observe };
}

function jobsOf(rows: MachineRow[]): number {
    return rows.reduce((sum, row) => sum + (row.node.online ? row.node.jobs.length : 0), 0);
}

type Deployed = { key: string; name: string; text: string };

function LogoStack({ models }: { models: Deployed[] }) {
    if (models.length === 0) {
        return null;
    }
    return (
        <span className="flex shrink-0 -space-x-1">
            {models.slice(0, STACKED).map((model) => (
                <span key={model.key} className="flex rounded-md ring-2 ring-muted">
                    <PublisherLogo name={model.name} modelKey={model.key} size="sm" />
                </span>
            ))}
        </span>
    );
}

function RunningSummary({ models, jobs }: { models: Deployed[]; jobs: number }) {
    const text = runningText(models.length, jobs);
    if (text === "") {
        return <Dash />;
    }
    const summary = (
        <span className="flex min-w-0 cursor-default items-center gap-2">
            <LogoStack models={models} />
            <span className="min-w-0 truncate text-muted-foreground tabular-nums">{text}</span>
        </span>
    );
    if (models.length === 0) {
        return summary;
    }
    return (
        <Tip
            tip={
                <ul className="flex flex-col gap-1">
                    {models.map((model) => (
                        <li key={model.key}>{model.text}</li>
                    ))}
                </ul>
            }
        >
            {summary}
        </Tip>
    );
}

function deployedOf(pools: PoolInfo[]): Deployed[] {
    const found = new Map<string, Deployed>();
    for (const pool of pools) {
        for (const model of pool.deployed ?? []) {
            found.set(model.model, {
                key: model.model,
                name: model.name,
                text: versioned(model.name, model.version),
            });
        }
    }
    return [...found.values()];
}

function onlineTone(online: number, machines: number): "success" | "warning" | "neutral" {
    if (online === machines) {
        return "success";
    }
    return online === 0 ? "neutral" : "warning";
}

function onlineState(online: number): "ready" | "stopped" {
    return online === 0 ? "stopped" : "ready";
}

function OnlineLine({ rows }: { rows: MachineRow[] }) {
    const online = rows.filter((row) => row.node.online).length;
    const text = online === 0 ? "All offline" : onlineText(online, rows.length);
    return (
        <span className="flex shrink-0 items-center gap-1.5">
            <StatusDot
                tone={onlineTone(online, rows.length)}
                state={onlineState(online)}
                size="sm"
                label={text}
            />
            <span className="tabular-nums">{text}</span>
        </span>
    );
}

function ProblemCount({ problems }: { problems: Problem[] }) {
    if (problems.length === 0) {
        return null;
    }
    const tone = problems.some((problem) => problem.severity === "critical")
        ? "destructive"
        : "warning";
    return (
        <Tip
            tip={
                <ul className="flex flex-col gap-1">
                    {problems.map((problem) => (
                        <li key={problem.id}>{problem.text}</li>
                    ))}
                </ul>
            }
        >
            <button
                type="button"
                className="shrink-0 rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
                <Badge variant={tone} className="tabular-nums">
                    {plural(problems.length, "problem")}
                </Badge>
            </button>
        </Tip>
    );
}

function CpuCell({ value, tip }: { value: number | null; tip: string }) {
    return value === null ? (
        <Dash />
    ) : (
        <UsageMeter fraction={value / 100} tip={tip} label="CPU busy" />
    );
}

function RamCell({ ram, tip }: { ram: { used: number; total: number } | null; tip: string }) {
    return ram === null ? (
        <Dash />
    ) : (
        <UsageMeter fraction={shareOf(ram.used, ram.total)} tip={tip} label="RAM in use" />
    );
}

function DeviceGlyph({ node }: { node: NodeInfo }) {
    if (node.system === "darwin") {
        return <IconDeviceLaptop aria-hidden="true" className="size-4" />;
    }
    return node.gpus.length > 0 ? (
        <IconServer aria-hidden="true" className="size-4" />
    ) : (
        <IconCpu aria-hidden="true" className="size-4" />
    );
}

function DeviceIcon({ node }: { node: NodeInfo }) {
    return (
        <Tip tip={systemText(node)}>
            <span
                className={cn(
                    ICON_BOX,
                    "cursor-default border bg-card text-muted-foreground",
                    node.online && "text-foreground",
                )}
            >
                <DeviceGlyph node={node} />
            </span>
        </Tip>
    );
}

function TreeGuide({ last }: { last: boolean }) {
    return (
        <span aria-hidden="true" className="pointer-events-none">
            <span className={cn("absolute left-6 top-0 border-l", last ? "h-1/2" : "bottom-0")} />
            <span className="absolute left-6 top-1/2 w-5 border-t" />
        </span>
    );
}

function PoolBand({
    pool,
    rows,
    problems,
    admin,
    token,
    open,
    onToggle,
}: {
    pool: PoolInfo;
    rows: MachineRow[];
    problems: Problem[];
    admin: boolean;
    token: PoolToken | undefined;
    open: boolean;
    onToggle: (open: boolean) => void;
}) {
    const cpu = fleetCpu(rows);
    const ram = fleetRam(rows);
    return (
        <TableRow
            id={`pool-${pool.name}`}
            className={cn(
                BAND,
                "scroll-mt-24 bg-muted transition-colors duration-150 hover:bg-muted data-flash:bg-highlight motion-reduce:transition-none",
            )}
        >
            <TableCell colSpan={POOL_LEAD} className={CELL}>
                <span className={LEADING}>
                    <RowToggle
                        open={open}
                        label={`${open ? "Hide" : "Show"} machines of ${pool.name}`}
                        onToggle={() => onToggle(!open)}
                    />
                    <span className={cn(ICON_BOX, "border bg-card")}>
                        <IconStack2 aria-hidden="true" className="size-5 text-muted-foreground" />
                    </span>
                    <span className={TWO_LINES}>
                        <span className="flex min-w-0 items-center gap-2">
                            <span className="shrink-0 font-semibold">{pool.name}</span>
                            <UseBadge workloads={pool.workloads} />
                            <ProblemCount problems={problems} />
                        </span>
                        <span className="flex min-w-0 items-center gap-1.5 text-sm text-muted-foreground">
                            <OnlineLine rows={rows} />
                            {pool.description && (
                                <>
                                    <span aria-hidden="true">·</span>
                                    <PoolDescription text={pool.description} />
                                </>
                            )}
                        </span>
                    </span>
                </span>
            </TableCell>
            <TableCell data-column="gpu" className={CELL}>
                <span className="block truncate text-muted-foreground">{fleetGpuText(rows)}</span>
            </TableCell>
            <TableCell data-column="memory" className={CELL}>
                <MemoryCell
                    memory={poolMemory(rows)}
                    offline={offlineCapacity(rows)}
                    label={`Pool ${pool.name} GPU memory`}
                    cpuOnly={rows.length > 0 && !rows.some((row) => hasGpuMemory(row.node))}
                />
            </TableCell>
            <TableCell data-column="cpu" className={CELL}>
                <CpuCell
                    value={cpu}
                    tip={`Average CPU load of the online machines in ${pool.name}`}
                />
            </TableCell>
            <TableCell data-column="ram" className={CELL}>
                <RamCell
                    ram={ram}
                    tip={
                        ram
                            ? `${bytes(ram.used)} of ${bytes(ram.total)} RAM in use across ${pool.name}`
                            : ""
                    }
                />
            </TableCell>
            <TableCell className={CELL}>
                <RunningSummary models={deployedOf([pool])} jobs={jobsOf(rows)} />
            </TableCell>
            <TableCell className={cn(CELL, "px-1 text-right")}>
                {admin && <PoolRowMenu pool={pool} token={token} />}
            </TableCell>
        </TableRow>
    );
}

function RoleLabel({ node }: { node: NodeInfo }) {
    const role = roleBadge(node);
    if (!role) {
        return null;
    }
    return (
        <Tip
            tip={
                <ul className="flex flex-col gap-1">
                    {role.tips.map((tip) => (
                        <li key={tip}>{tip}</li>
                    ))}
                </ul>
            }
        >
            <span className="cursor-default">{role.label}</span>
        </Tip>
    );
}

function MachineLine({
    row,
    problems,
    last,
    onOpen,
}: {
    row: MachineRow;
    problems: Problem[];
    last: boolean;
    onOpen: (row: MachineRow) => void;
}) {
    const { node } = row;
    const cpu = cpuOf(node);
    const ram = ramOf(node);
    const known = ram.used !== null && ram.total ? { used: ram.used, total: ram.total } : null;
    return (
        <TableRow
            {...rowEvents(() => onOpen(row))}
            aria-label={node.host}
            className={cn(
                ROW,
                "group/row cursor-pointer outline-none focus-visible:bg-secondary",
                !node.online && "text-muted-foreground",
            )}
        >
            <TableCell data-column="host" className={cn(CELL, "relative")}>
                <TreeGuide last={last} />
                <span className={LEADING}>
                    <span className="w-6 shrink-0" />
                    <DeviceIcon node={node} />
                    <span className={TWO_LINES}>
                        <FitText
                            text={node.host}
                            className={cn("font-mono", node.online && "text-foreground")}
                        />
                        <span className={SUBLINE}>
                            <RoleLabel node={node} />
                            {roleBadge(node) && " · "}
                            {machineFacts(node)}
                        </span>
                    </span>
                </span>
            </TableCell>
            <TableCell data-column="status" className={CELL}>
                <StatusCell items={machineStatuses(row, problems)} />
            </TableCell>
            <TableCell data-column="gpu" className={CELL}>
                <span className="block truncate" title={gpuText(node)}>
                    {gpuText(node, true)}
                </span>
            </TableCell>
            <TableCell data-column="memory" className={CELL}>
                <MemoryCell
                    memory={memoryOf(row)}
                    offline={node.online ? null : capacityOf(node)}
                    label={`${node.host} GPU memory`}
                    cpuOnly={!hasGpuMemory(node)}
                />
            </TableCell>
            <TableCell data-column="cpu" className={CELL}>
                <CpuCell
                    value={cpu}
                    tip={
                        cpu === null
                            ? ""
                            : `CPU ${Math.round(cpu)}% busy across ${plural(node.cpu_count, "core")}`
                    }
                />
            </TableCell>
            <TableCell data-column="ram" className={CELL}>
                <RamCell
                    ram={known}
                    tip={known ? `${bytes(known.used)} of ${bytes(known.total)} RAM in use` : ""}
                />
            </TableCell>
            <TableCell className={CELL}>
                {node.online ? (
                    <RunningChips models={modelChips(row)} jobs={jobChips(node)} host={node.host} />
                ) : (
                    <Dash />
                )}
            </TableCell>
            <TableCell className={cn(CELL, "px-1 text-right")}>
                <IconChevronRight
                    aria-hidden="true"
                    className="ml-auto size-4 text-muted-foreground opacity-0 transition-opacity duration-150 group-hover/row:opacity-100 group-focus-visible/row:opacity-100 motion-reduce:transition-none"
                />
            </TableCell>
        </TableRow>
    );
}

function onlineText(online: number, machines: number): string {
    return online === machines
        ? `${count(online)} online`
        : `${count(online)} of ${count(machines)} online`;
}

function TotalsRow({ pools, rows }: { pools: PoolInfo[]; rows: MachineRow[] }) {
    const machines = distinctMachines(rows);
    const online = machines.filter((row) => row.node.online).length;
    const gpus = machines.reduce((sum, row) => sum + gpuCount(row.node), 0);
    const shared = rows.length - machines.length;
    const cpu = fleetCpu(rows);
    const ram = fleetRam(rows);
    const status = (
        <span className="flex min-w-0 items-center gap-2">
            <StatusDot
                tone={onlineTone(online, machines.length)}
                state={onlineState(online)}
                label={onlineText(online, machines.length)}
            />
            <span className="truncate">{onlineText(online, machines.length)}</span>
        </span>
    );
    return (
        <TableFooter className="border-t bg-transparent font-normal text-foreground">
            <TableRow className={cn(BAND, "hover:bg-transparent")}>
                <TableCell data-column="host" className={CELL}>
                    <span className={LEADING}>
                        <span className="w-6 shrink-0" />
                        <span className={cn(ICON_BOX, "border bg-card")}>
                            <IconSum aria-hidden="true" className="size-5 text-muted-foreground" />
                        </span>
                        <span className={TWO_LINES}>
                            <span className="truncate font-semibold">All pools</span>
                            <span className={SUBLINE}>
                                {`${plural(pools.length, "pool")} · ${plural(machines.length, "machine")}`}
                            </span>
                        </span>
                    </span>
                </TableCell>
                <TableCell data-column="status" className={CELL}>
                    {shared > 0 ? (
                        <Tip
                            tip={`${plural(rows.length, "worker")} on ${plural(machines.length, "machine")}. A machine in more than one pool is counted once here; its workers share its GPU and memory.`}
                        >
                            {status}
                        </Tip>
                    ) : (
                        status
                    )}
                </TableCell>
                <TableCell data-column="gpu" className={cn(CELL, "tabular-nums")}>
                    <Tip tip={fleetGpuText(rows)}>
                        <span className="cursor-default">{plural(gpus, "GPU")}</span>
                    </Tip>
                </TableCell>
                <TableCell data-column="memory" className={CELL}>
                    <MemoryCell
                        memory={poolMemory(machines)}
                        offline={offlineCapacity(machines)}
                        label="Total GPU memory"
                    />
                </TableCell>
                <TableCell data-column="cpu" className={CELL}>
                    <CpuCell value={cpu} tip="Average CPU load of every online machine" />
                </TableCell>
                <TableCell data-column="ram" className={CELL}>
                    <RamCell
                        ram={ram}
                        tip={
                            ram
                                ? `${bytes(ram.used)} of ${bytes(ram.total)} RAM in use across every machine`
                                : ""
                        }
                    />
                </TableCell>
                <TableCell className={CELL}>
                    <RunningSummary models={deployedOf(pools)} jobs={jobsOf(rows)} />
                </TableCell>
                <TableCell className={CELL} />
            </TableRow>
        </TableFooter>
    );
}

function gatewayStatus(gateway: GatewayInfo): StatusItem {
    if (!gateway.online) {
        return {
            key: "offline",
            label: "Offline",
            tone: "neutral",
            state: "stopped",
            since: gateway.seen_at,
            active: false,
            tip: `No check-in since ${exactTime(gateway.seen_at)}`,
            rank: 4,
        };
    }
    if (!gateway.current) {
        return {
            key: "behind",
            label: "Config behind",
            tone: "warning",
            active: false,
            tip: "It serves an older config than the coordinator's latest.",
            rank: 2,
        };
    }
    return {
        key: "healthy",
        label: "Healthy",
        tone: "success",
        active: false,
        tip: `Checked in ${exactTime(gateway.seen_at)}`,
        rank: 0,
    };
}

function GatewayBand({ gateways }: { gateways: GatewayInfo[] }) {
    const online = gateways.filter((gateway) => gateway.online).length;
    const text = online === 0 ? "All offline" : onlineText(online, gateways.length);
    return (
        <TableRow className={cn(BAND, "bg-muted hover:bg-muted")}>
            <TableCell colSpan={SPAN} className={CELL}>
                <span className={LEADING}>
                    <span className="w-6 shrink-0" />
                    <span className={cn(ICON_BOX, "border bg-card")}>
                        <IconRouter aria-hidden="true" className="size-5 text-muted-foreground" />
                    </span>
                    <span className={TWO_LINES}>
                        <span className="shrink-0 font-semibold">Gateways</span>
                        <span className="flex min-w-0 items-center gap-1.5 text-sm text-muted-foreground">
                            <StatusDot
                                tone={onlineTone(online, gateways.length)}
                                state={onlineState(online)}
                                size="sm"
                                label={text}
                            />
                            <span className="tabular-nums">{text}</span>
                            <span aria-hidden="true">·</span>
                            <span>Machines that run only a gateway</span>
                        </span>
                    </span>
                </span>
            </TableCell>
        </TableRow>
    );
}

function GatewayLine({
    gateway,
    last,
    onOpen,
}: {
    gateway: GatewayInfo;
    last: boolean;
    onOpen: (gateway: GatewayInfo) => void;
}) {
    return (
        <TableRow
            {...rowEvents(() => onOpen(gateway))}
            aria-label={gateway.host}
            className={cn(
                ROW,
                "group/row cursor-pointer outline-none focus-visible:bg-secondary",
                !gateway.online && "text-muted-foreground",
            )}
        >
            <TableCell data-column="host" className={cn(CELL, "relative")}>
                <TreeGuide last={last} />
                <span className={LEADING}>
                    <span className="w-6 shrink-0" />
                    <span
                        className={cn(
                            ICON_BOX,
                            "border bg-card text-muted-foreground",
                            gateway.online && "text-foreground",
                        )}
                    >
                        <IconRouter aria-hidden="true" className="size-4" />
                    </span>
                    <span className={TWO_LINES}>
                        <span className="flex min-w-0 items-center gap-2">
                            <FitText
                                text={gateway.host}
                                className={cn("font-mono", gateway.online && "text-foreground")}
                            />
                            <Badge variant="outline" className="shrink-0">
                                Gateway
                            </Badge>
                        </span>
                        <span className={cn(SUBLINE, "font-mono")}>
                            {gateway.address ?? "No address reported"}
                        </span>
                    </span>
                </span>
            </TableCell>
            <TableCell data-column="status" className={CELL}>
                <StatusCell items={[gatewayStatus(gateway)]} />
            </TableCell>
            <TableCell data-column="gpu" className={CELL}>
                <Dash />
            </TableCell>
            <TableCell data-column="memory" className={CELL}>
                <Dash />
            </TableCell>
            <TableCell data-column="cpu" className={CELL}>
                <Dash />
            </TableCell>
            <TableCell data-column="ram" className={CELL}>
                <Dash />
            </TableCell>
            <TableCell className={CELL}>
                <span className="truncate text-muted-foreground tabular-nums">
                    {plural(gateway.routes, "model name")}
                </span>
            </TableCell>
            <TableCell className={cn(CELL, "px-1 text-right")}>
                <IconChevronRight
                    aria-hidden="true"
                    className="ml-auto size-4 text-muted-foreground opacity-0 transition-opacity duration-150 group-hover/row:opacity-100 group-focus-visible/row:opacity-100 motion-reduce:transition-none"
                />
            </TableCell>
        </TableRow>
    );
}

function gatewayRows(gateways: GatewayInfo[], onOpen: (gateway: GatewayInfo) => void): ReactNode[] {
    if (gateways.length === 0) {
        return [];
    }
    return [
        <GatewayBand key="gateways" gateways={gateways} />,
        ...gateways.map((gateway, index) => (
            <GatewayLine
                key={`gateway:${gateway.host}`}
                gateway={gateway}
                last={index === gateways.length - 1}
                onOpen={onOpen}
            />
        )),
    ];
}

function bodyRows({
    groups,
    problems,
    admin,
    tokens,
    sort,
    open,
    onOpen,
}: {
    groups: { pool: PoolInfo; rows: MachineRow[] }[];
    problems: Problem[] | undefined;
    admin: boolean;
    tokens: PoolToken[] | undefined;
    sort: Sort | null;
    open: OpenRows;
    onOpen: (row: MachineRow) => void;
}): ReactNode[] {
    return groups.flatMap(({ pool, rows }) => {
        const poolKey = `pool:${pool.name}`;
        const poolOpen = open.isOpen(poolKey, true);
        const band = (
            <PoolBand
                key={poolKey}
                pool={pool}
                rows={rows}
                problems={poolProblems(problems, pool.name)}
                admin={admin}
                token={tokens?.find((token) => token.pool === pool.name)}
                open={poolOpen}
                onToggle={(next) => open.set(poolKey, next)}
            />
        );
        if (!poolOpen) {
            return [band];
        }
        return [
            band,
            ...sortRows(rows, sort, problems).map((row, index) => (
                <MachineLine
                    key={`machine:${row.node.id}`}
                    row={row}
                    problems={problemsOfMachine(problems, row.node.id)}
                    last={index === rows.length - 1}
                    onOpen={onOpen}
                />
            )),
        ];
    });
}

export function PoolTable({
    pools,
    shown,
    gateways = [],
    onOpenGateway = () => undefined,
    problems,
    admin,
    tokens,
    sort,
    onSort,
    open,
    onOpen,
    sizing,
    loading,
    empty,
    menu,
}: {
    pools: PoolInfo[];
    shown: MachineRow[];
    gateways?: GatewayInfo[];
    onOpenGateway?: (gateway: GatewayInfo) => void;
    problems: Problem[] | undefined;
    admin: boolean;
    tokens: PoolToken[] | undefined;
    sort: Sort | null;
    onSort: (key: SortKey) => void;
    open: OpenRows;
    onOpen: (row: MachineRow) => void;
    sizing: ColumnSizing;
    loading: boolean;
    empty: ReactNode;
    menu?: ReactNode;
}) {
    const groups = pools
        .map((pool) => ({ pool, rows: shown.filter((row) => row.pool.name === pool.name) }))
        .filter((group) => group.rows.length > 0);
    const body = [
        ...bodyRows({ groups, problems, admin, tokens, sort, open, onOpen }),
        ...gatewayRows(gateways, onOpenGateway),
    ];
    return (
        <Table ref={sizing.tableRef} style={sizing.tableStyle} className="[&_td]:overflow-hidden">
            <colgroup>
                {COLUMNS.map((column) => (
                    <col key={column.id} style={sizing.colStyle(column.id)} />
                ))}
                <col style={sizing.colStyle(ACTIONS.id)} />
            </colgroup>
            <TableHeader>
                <TableRow className="hover:bg-transparent">
                    {COLUMNS.map((column) => (
                        <SortHead
                            key={column.id}
                            label={column.label}
                            description={column.description}
                            sortKey={column.id}
                            numeric={column.numeric}
                            sort={sort}
                            onSort={onSort}
                            sizing={sizing}
                        />
                    ))}
                    <TableHead data-column={ACTIONS.id} className="px-1 text-right">
                        {menu}
                    </TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {loading ? (
                    <SkeletonTableRows
                        label="Loading machines"
                        rows={4}
                        lines={2}
                        columns={["fill", "w-16", "w-10", "w-24", "w-12", "w-12", "w-28", ""]}
                        cellClassName={cn(ROW, CELL)}
                    />
                ) : body.length > 0 ? (
                    body
                ) : (
                    <TableRow className="hover:bg-transparent">
                        <TableCell
                            colSpan={SPAN}
                            className="h-32 text-center text-muted-foreground"
                        >
                            {empty}
                        </TableCell>
                    </TableRow>
                )}
            </TableBody>
            {groups.length > 1 && (
                <TotalsRow pools={groups.map((group) => group.pool)} rows={shown} />
            )}
        </Table>
    );
}
