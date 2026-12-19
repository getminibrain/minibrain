import {
    Badge,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Link,
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    Tip,
} from "obp-ui";
import { type ReactNode, useRef } from "react";
import type { Problem } from "~/api/problemQueries";
import type { components } from "~/api/schema";
import { EngineFailureActions } from "~/components/EngineFailure";
import { PoolLink } from "~/components/PoolLink";
import { UsageGauge } from "~/components/UsageGauge";
import { When } from "~/components/When";
import {
    type StatusDotState,
    StatusText,
    type Tone,
    percentOf,
} from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { actorLabel, auditHref } from "~/lib/audit";
import { count, plural } from "~/lib/format";
import { kindNoun } from "~/lib/jobs";
import { jobHref, modelPageHref } from "~/lib/modelLinks";
import { bytes, exactTime, relativeTime } from "~/lib/time";
import { GpuMemory } from "./GpuMemory";
import { MachineActions } from "./MachineActions";
import { LiveMetrics } from "./MachineLive";
import {
    MEMORY_LABELS,
    type MemoryView,
    engineLabel,
    engineState,
    estimatedView,
    jobLink,
    jobSubject,
    measuredView,
    servedHref,
    versioned,
} from "./activity";
import { RestartFix } from "./commands";
import { type MachineRow, machineStatus, roleBadge, versionDrift } from "./machines";
import type { InfrastructureInfo, NodeInfo, ReplicaInfo } from "./parts";

type GatewayInfo = components["schemas"]["GatewayInfo"];
type WaitingModel = components["schemas"]["WaitingModel"];

const SHOWN_MODELS = 5;
const LINK = "text-primary hover:underline";

const OUTCOMES: Record<string, { label: string; tone: Tone; state: StatusDotState }> = {
    succeeded: { label: "Done", tone: "success", state: "ready" },
    failed: { label: "Failed", tone: "destructive", state: "failed" },
    lost: { label: "Lost", tone: "warning", state: "failed" },
    cancelled: { label: "Cancelled", tone: "neutral", state: "stopped" },
};

const SYSTEMS: Record<string, string> = { linux: "Linux", darwin: "macOS", windows: "Windows" };

function Section({
    title,
    meta,
    children,
}: {
    title: string;
    meta?: ReactNode;
    children: ReactNode;
}) {
    return (
        <section aria-label={title} className="flex min-w-0 flex-col gap-3">
            <div className="flex min-w-0 items-baseline justify-between gap-3">
                <h3 className="text-base font-semibold">{title}</h3>
                {meta && (
                    <span className="truncate text-sm text-muted-foreground tabular-nums">
                        {meta}
                    </span>
                )}
            </div>
            {children}
        </section>
    );
}

type Spec = { label: string; value: ReactNode; wide?: boolean };

function SpecGrid({ items }: { items: Spec[] }) {
    return (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
            {items.map((item) => (
                <div
                    key={item.label}
                    className={
                        item.wide ? "col-span-2 flex min-w-0 flex-col" : "flex min-w-0 flex-col"
                    }
                >
                    <dt className="text-sm text-muted-foreground">{item.label}</dt>
                    <dd className="min-w-0 break-words tabular-nums">{item.value}</dd>
                </div>
            ))}
        </dl>
    );
}

function systemName(system: string): string {
    return SYSTEMS[system.toLowerCase()] ?? system;
}

function gpuHeadline(node: NodeInfo): string {
    if (node.gpus.length === 0) {
        return node.accelerator === "cpu" ? "CPU only" : node.accelerator_name || "No GPU";
    }
    const names = new Map<string, number>();
    for (const gpu of node.gpus) {
        names.set(gpu.name, (names.get(gpu.name) ?? 0) + 1);
    }
    const each = [...names.entries()].map(([name, found]) =>
        found > 1 ? `${found} × ${name}` : name,
    );
    const total = node.gpus.reduce((sum, gpu) => sum + gpu.memory_bytes, 0);
    return `${each.join(" + ")} · ${bytes(total)}`;
}

function diskSpecs(row: MachineRow, info: InfrastructureInfo | undefined): Spec[] {
    if (row.node.roles.includes("coordinator")) {
        const disks = new Map<string, NonNullable<InfrastructureInfo["stores"]>[number]>();
        for (const store of info?.stores ?? []) {
            if (store.total_bytes && store.free_bytes !== null && store.free_bytes !== undefined) {
                disks.set(store.disk ?? store.name, store);
            }
        }
        return [...disks.values()].map((store) => ({
            label: store.mount ? `Disk ${store.mount}` : `Disk for ${store.name}`,
            value: `${bytes(store.free_bytes)} free of ${bytes(store.total_bytes)}`,
        }));
    }
    return (row.node.disks ?? [])
        .filter(
            (disk) => disk.total_bytes && disk.free_bytes !== null && disk.free_bytes !== undefined,
        )
        .map((disk) => ({
            label: `Disk ${disk.mount ?? disk.path}`,
            value: `${bytes(disk.free_bytes)} free of ${bytes(disk.total_bytes)}`,
        }));
}

function roleText(node: NodeInfo): string {
    return roleBadge(node)?.label ?? node.roles.join(", ");
}

function checkIn(node: NodeInfo): ReactNode {
    if (node.roles.includes("coordinator")) {
        return "This is the coordinator";
    }
    return node.seen_at ? (
        <Tip tip={exactTime(node.seen_at)}>
            <span className="cursor-default">{relativeTime(node.seen_at)}</span>
        </Tip>
    ) : (
        "Never"
    );
}

function gatewaySpec(gateway: GatewayInfo | undefined): Spec[] {
    if (!gateway) {
        return [];
    }
    return [
        {
            label: "Gateway",
            wide: true,
            value: (
                <span className="flex flex-wrap items-center gap-x-2">
                    <GatewayState gateway={gateway} />
                    {gateway.address && (
                        <span className="font-mono text-sm">{gateway.address}</span>
                    )}
                </span>
            ),
        },
    ];
}

function Hardware({
    row,
    info,
    gateway,
}: {
    row: MachineRow;
    info: InfrastructureInfo | undefined;
    gateway: GatewayInfo | undefined;
}) {
    const { node } = row;
    const can = useCan();
    const visible = node.visible_devices ?? [];
    const address = node.roles.includes("coordinator") ? window.location.host : node.address;
    const items: Spec[] = [
        {
            label: "Memory for models",
            value: node.usable_bytes
                ? `${bytes(node.usable_bytes)} ${MEMORY_LABELS[node.accelerator] ?? "RAM"}`
                : "Not reported",
        },
        { label: "RAM", value: node.ram_bytes ? bytes(node.ram_bytes) : "Not reported" },
        {
            label: "CPU",
            value: [`${count(node.cpu_count)} cores`, node.arch].filter(Boolean).join(" · "),
        },
        { label: "OS", value: systemName(node.system) },
        {
            label: "Address",
            value: address ? <span className="font-mono">{address}</span> : "Not reported",
        },
        { label: "Role", value: roleText(node) },
        ...(node.accelerator === "cuda"
            ? [{ label: "Visible GPUs", value: visible.length > 0 ? visible.join(", ") : "All" }]
            : []),
        {
            label: "Backends",
            value:
                node.engines.length > 0
                    ? node.engines.map(engineLabel).join(", ")
                    : "None reported",
        },
        ...diskSpecs(row, info),
        { label: "Last check-in", value: checkIn(node) },
        ...joinedSpecs(node, can.admin),
        ...gatewaySpec(gateway),
    ];
    return (
        <section aria-label="Hardware" className="flex flex-col gap-4 rounded-md border p-4">
            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm text-muted-foreground">Hardware</span>
                <span className="text-lg font-medium tabular-nums">{gpuHeadline(node)}</span>
            </div>
            <SpecGrid items={items} />
        </section>
    );
}

type ModelLine = {
    key: string;
    name: ReactNode;
    backend: string | null;
    state: { label: string; tone: Tone; active: boolean; state?: StatusDotState };
    memory: number | null;
};

function servedName(engine: ReplicaInfo): ReactNode {
    const [first, ...rest] = engine.serves;
    if (!first) {
        return (
            <Link href={modelPageHref(engine.base_model)} className={LINK}>
                {engine.base_name ?? engine.base_model}
            </Link>
        );
    }
    const main = (
        <Link href={servedHref(first)} className={LINK}>
            {versioned(first.name, first.version)}
        </Link>
    );
    if (rest.length === 0) {
        return main;
    }
    return (
        <span className="flex min-w-0 items-baseline gap-1.5">
            {main}
            <Tip
                tip={
                    <ul className="flex flex-col gap-1">
                        {rest.map((served) => (
                            <li key={served.model}>{versioned(served.name, served.version)}</li>
                        ))}
                    </ul>
                }
            >
                <span className="cursor-default text-sm text-muted-foreground">{`+${rest.length}`}</span>
            </Tip>
        </span>
    );
}

export function gpusText(copies: number[][] | undefined): string | null {
    if (!copies || copies.length === 0) {
        return null;
    }
    const devices = copies.flat();
    const noun = devices.length === 1 ? "GPU" : "GPUs";
    const where = `${noun} ${devices.join(", ")}`;
    if (copies.length > 1) {
        return `${copies.length} copies on ${where}`;
    }
    return devices.length > 1 ? `split over ${where}` : `on ${where}`;
}

function engineLine(engine: ReplicaInfo, node: NodeInfo): ModelLine {
    const state = engineState(engine.state);
    const adapters = engine.serves.reduce((sum, served) => sum + (served.adapter_bytes ?? 0), 0);
    const gpus = gpusText(node.engine_gpus?.[engine.base_model]);
    return {
        key: engine.id,
        name: servedName(engine),
        backend: gpus ? `${engineLabel(engine.engine)} · ${gpus}` : engineLabel(engine.engine),
        state: {
            label: engine.failure ? `${state.label} · ${engine.failure.label}` : state.label,
            tone: state.tone,
            state: state.state,
            active: state.active,
        },
        memory: engine.weights_bytes ? engine.weights_bytes + adapters : null,
    };
}

function waitingLine(waiting: WaitingModel): ModelLine {
    return {
        key: `waiting-${waiting.base_model}`,
        name: (
            <Link href={modelPageHref(waiting.base_model)} className={LINK}>
                {waiting.name}
            </Link>
        ),
        backend: null,
        state: { label: "Waiting for a free port", tone: "warning", active: false },
        memory: null,
    };
}

function Models({ row }: { row: MachineRow }) {
    const { node, engines } = row;
    const lines = [
        ...engines.map((engine) => engineLine(engine, node)),
        ...(node.waiting ?? []).map(waitingLine),
    ];
    const shown = lines.slice(0, SHOWN_MODELS);
    const more = lines.length - shown.length;
    const running = engines.filter((engine) => engine.state === "ready").length;
    return (
        <Section
            title="Models"
            meta={
                lines.length > 0
                    ? `${count(running)} of ${plural(lines.length, "model")} ready`
                    : null
            }
        >
            {lines.length === 0 ? (
                <p className="text-muted-foreground">
                    {node.online ? "No model runs here." : "Nothing runs while offline."}
                </p>
            ) : (
                <ul
                    aria-label="Models on this machine"
                    className="flex flex-col divide-y rounded-md border"
                >
                    {shown.map((line) => (
                        <li
                            key={line.key}
                            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 px-3 py-2"
                        >
                            <span className="flex min-w-0 flex-col">
                                <span className="min-w-0 truncate">{line.name}</span>
                                <StatusText
                                    tone={line.state.tone}
                                    state={line.state.state}
                                    active={line.state.active}
                                    className="min-w-0 text-sm text-muted-foreground"
                                >
                                    <span className="truncate">
                                        {line.backend
                                            ? `${line.state.label} · ${line.backend}`
                                            : line.state.label}
                                    </span>
                                </StatusText>
                            </span>
                            <span className="text-sm text-muted-foreground tabular-nums">
                                {line.memory ? bytes(line.memory) : ""}
                            </span>
                        </li>
                    ))}
                    {more > 0 && (
                        <li className="px-3 py-2 text-sm">
                            <Link
                                href={`/infrastructure/machines?group=model&q=${encodeURIComponent(node.host)}`}
                                className={LINK}
                            >
                                {`${plural(more, "more model")} on ${node.host}`}
                            </Link>
                        </li>
                    )}
                </ul>
            )}
        </Section>
    );
}

function MemoryGauge({ view, host }: { view: MemoryView | null; host: string }) {
    if (view === null) {
        return null;
    }
    return (
        <UsageGauge
            segments={view.segments}
            capacity={view.capacity}
            basis={view.basis}
            label={`${host} memory`}
        />
    );
}

function Usage({ row }: { row: MachineRow }) {
    const { node, engines } = row;
    const measured = measuredView(node);
    const estimated = estimatedView(node, engines);
    const sampled = node.online && node.metrics ? `Sampled ${relativeTime(node.metrics.at)}` : null;
    return (
        <Section title="Usage" meta={sampled}>
            <MemoryGauge view={measured ?? estimated} host={node.host} />
            <LiveMetrics row={row} />
        </Section>
    );
}

type JobLine = {
    key: string;
    href: string;
    text: string;
    status: ReactNode;
    when: ReactNode;
};

function Jobs({ node }: { node: NodeInfo }) {
    const recent = node.recent ?? [];
    const lines: JobLine[] = [
        ...node.jobs.map((job) => ({
            key: `running-${job.id}`,
            href: jobLink(job),
            text: `${kindNoun(job.kind)} ${jobSubject(job)}`,
            status: (
                <StatusText
                    tone="info"
                    active
                    progress={job.progress > 0 ? percentOf(job.progress) : null}
                    className="tabular-nums"
                >
                    {`Running · ${Math.round(job.progress * 100)}%`}
                </StatusText>
            ),
            when: job.memory_bytes ? (
                <span className="text-muted-foreground">{`${bytes(job.memory_bytes)} planned`}</span>
            ) : (
                <span className="text-muted-foreground">Now</span>
            ),
        })),
        ...recent.map((job) => {
            const outcome = OUTCOMES[job.outcome] ?? OUTCOMES.cancelled;
            return {
                key: `done-${job.id}-${job.finished_at}`,
                href: jobHref(job),
                text: `${kindNoun(job.kind)} ${jobSubject(job)}`,
                status: (
                    <StatusText tone={outcome.tone} state={outcome.state} since={job.finished_at}>
                        {outcome.label}
                    </StatusText>
                ),
                when: <When value={job.finished_at} className="text-muted-foreground" />,
            };
        }),
    ];
    return (
        <Section
            title="Jobs"
            meta={node.jobs.length > 0 ? `${count(node.jobs.length)} running` : null}
        >
            {lines.length === 0 ? (
                <p className="text-muted-foreground">No job has run here yet.</p>
            ) : (
                <div className="rounded-md border">
                    <Table aria-label="Jobs on this machine">
                        <TableHeader>
                            <TableRow className="hover:bg-transparent">
                                <TableHead>Job</TableHead>
                                <TableHead>Status</TableHead>
                                <TableHead className="text-right">When</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {lines.map((line) => (
                                <TableRow key={line.key} className="hover:bg-transparent">
                                    <TableCell className="max-w-64 truncate">
                                        <Link href={line.href} className={LINK}>
                                            {line.text}
                                        </Link>
                                    </TableCell>
                                    <TableCell>{line.status}</TableCell>
                                    <TableCell className="text-right whitespace-nowrap">
                                        {line.when}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            )}
        </Section>
    );
}

function Versions({ node, coordinator }: { node: NodeInfo; coordinator: Record<string, string> }) {
    const isCoordinator = node.roles.includes("coordinator");
    const versions = node.versions ?? {};
    const drift = new Set(versionDrift(node, coordinator).map((line) => line.split(" ")[0]));
    const names = [
        ...new Set([...Object.keys(versions), ...(isCoordinator ? [] : Object.keys(coordinator))]),
    ];
    return (
        <Collapsible defaultOpen={drift.size > 0}>
            <CollapsibleTrigger>
                {drift.size > 0 ? `Versions · ${plural(drift.size, "difference")}` : "Versions"}
            </CollapsibleTrigger>
            <CollapsibleContent className="pt-3">
                {names.length === 0 ? (
                    <p className="text-muted-foreground">
                        This machine has not reported its versions.
                    </p>
                ) : (
                    <div className="rounded-md border">
                        <Table>
                            <TableHeader>
                                <TableRow className="hover:bg-transparent">
                                    <TableHead>Library</TableHead>
                                    <TableHead>This machine</TableHead>
                                    {!isCoordinator && <TableHead>Coordinator</TableHead>}
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {names.map((name) => (
                                    <TableRow
                                        key={name}
                                        className={
                                            drift.has(name)
                                                ? "bg-warning-soft hover:bg-warning-soft"
                                                : "hover:bg-transparent"
                                        }
                                    >
                                        <TableCell>{name}</TableCell>
                                        <TableCell className="font-mono">
                                            {drift.has(name) ? (
                                                <StatusText tone="warning">
                                                    {versions[name]}
                                                </StatusText>
                                            ) : (
                                                (versions[name] ?? "–")
                                            )}
                                        </TableCell>
                                        {!isCoordinator && (
                                            <TableCell className="font-mono text-muted-foreground">
                                                {coordinator[name] ?? "–"}
                                            </TableCell>
                                        )}
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </div>
                )}
            </CollapsibleContent>
        </Collapsible>
    );
}

const APPROVE_ACTION = "join_request.approve";

function Approval({ node, auditable }: { node: NodeInfo; auditable: boolean }) {
    const approval = node.approval;
    if (!approval) {
        return <span>Approved; its audit event was deleted</span>;
    }
    const href = auditHref({
        action: APPROVE_ACTION,
        target: approval.code,
        event: String(approval.event_id),
    });
    return (
        <span>
            {`By ${actorLabel(approval.actor, approval.actor_name)} · `}
            <When value={approval.at} />
            {auditable && (
                <>
                    {" · "}
                    <Link href={href} className={LINK}>
                        Audit log
                    </Link>
                </>
            )}
        </span>
    );
}

function joinedSpecs(node: NodeInfo, auditable: boolean): Spec[] {
    if (node.joined === "coordinator") {
        return [];
    }
    if (node.joined === "approval") {
        return [{ label: "Joined", value: <Approval node={node} auditable={auditable} /> }];
    }
    if (node.joined === "local") {
        return [{ label: "Joined", value: "Local worker token" }];
    }
    return [{ label: "Joined", value: "Pool join token" }];
}

const TONES: Record<Problem["severity"], Tone> = {
    critical: "destructive",
    warning: "warning",
    info: "info",
};

function DiskFix({ problem, node }: { problem: Problem; node: NodeInfo }) {
    if (node.roles.includes("coordinator")) {
        return (
            <span>
                {"See what takes the space and remove what you no longer need: "}
                <Link href="/infrastructure/storage" className={LINK}>
                    Storage
                </Link>
            </span>
        );
    }
    const disk = (node.disks ?? []).find((item) => problem.id.endsWith(`:${item.path}`));
    return (
        <span>
            {disk?.minibrain_bytes
                ? `Free up space on ${node.host}: minibrain keeps ${bytes(disk.minibrain_bytes)} in ${disk.path}.`
                : `Free up space on ${node.host}.`}
        </span>
    );
}

function SharedFix({ node }: { node: NodeInfo }) {
    return (
        <>
            <span>{`Keep one worker on ${node.host} and stop the others.`}</span>
            {node.accelerator === "cuda" && (
                <span>
                    {"Or give each worker its own GPUs: restart one with "}
                    <code className="font-mono">--gpus device=0</code>
                    {" and the other with "}
                    <code className="font-mono">--gpus device=1</code>.
                </span>
            )}
        </>
    );
}

function Fix({ problem, row }: { problem: Problem; row: MachineRow }) {
    if (problem.kind === "machine_offline") {
        return <RestartFix node={row.node} pool={row.pool.name} />;
    }
    if (problem.kind === "version_mismatch") {
        return (
            <>
                <span>{`Install the versions the coordinator runs on ${row.node.host}, then restart it.`}</span>
                <RestartFix node={row.node} pool={row.pool.name} />
            </>
        );
    }
    if (problem.kind === "disk_low") {
        return <DiskFix problem={problem} node={row.node} />;
    }
    if (problem.kind === "shared_machine") {
        return <SharedFix node={row.node} />;
    }
    if (problem.failure) {
        return (
            <>
                <span>{problem.failure.advice}</span>
                <EngineFailureActions failure={problem.failure} />
            </>
        );
    }
    return (
        <span>
            {"Check the model's deployment and its weights: "}
            <Link href={problem.href} className={LINK}>
                Open the model
            </Link>
        </span>
    );
}

function Problems({ row, problems }: { row: MachineRow; problems: Problem[] }) {
    if (problems.length === 0) {
        return null;
    }
    return (
        <section aria-label="Problems" className="flex flex-col gap-3 rounded-md border p-3">
            {problems.map((problem) => (
                <div key={problem.id} className="flex min-w-0 flex-col gap-1">
                    <StatusText tone={TONES[problem.severity]} className="whitespace-normal">
                        {problem.text}
                    </StatusText>
                    {problem.failure && (
                        <p className="pl-4 text-sm break-words text-muted-foreground">
                            {problem.failure.text}
                        </p>
                    )}
                </div>
            ))}
            <Collapsible>
                <CollapsibleTrigger>How to fix</CollapsibleTrigger>
                <CollapsibleContent className="flex flex-col gap-3 pt-3">
                    {problems.map((problem) => (
                        <div
                            key={problem.id}
                            className="flex min-w-0 flex-col items-start gap-1.5 text-sm text-muted-foreground"
                        >
                            <Fix problem={problem} row={row} />
                        </div>
                    ))}
                </CollapsibleContent>
            </Collapsible>
        </section>
    );
}

export function GatewayState({ gateway }: { gateway: GatewayInfo }) {
    if (!gateway.online) {
        return (
            <StatusText tone="neutral" state="stopped">
                Offline
            </StatusText>
        );
    }
    return gateway.current ? (
        <StatusText tone="success">Healthy</StatusText>
    ) : (
        <StatusText tone="warning">Config behind</StatusText>
    );
}

function Header({ title, children }: { title: string; children: ReactNode }) {
    return (
        <SheetHeader>
            <SheetTitle className="font-mono">{title}</SheetTitle>
            <SheetDescription asChild>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">{children}</div>
            </SheetDescription>
        </SheetHeader>
    );
}

function MachineBody({
    row,
    coordinator,
    info,
    problems,
    gateway,
}: {
    row: MachineRow;
    coordinator: Record<string, string>;
    info: InfrastructureInfo | undefined;
    problems: Problem[];
    gateway: GatewayInfo | undefined;
}) {
    const status = machineStatus(row.node, row.engines);
    const role = roleBadge(row.node);
    return (
        <>
            <Header title={row.node.host}>
                <StatusText
                    tone={status.tone}
                    state={status.state}
                    active={status.active}
                    since={row.node.online ? null : row.node.seen_at}
                >
                    {status.label}
                </StatusText>
                {role && <Badge variant="outline">{role.label}</Badge>}
                <span className="flex items-center gap-1">
                    {"Pool "}
                    <PoolLink name={row.pool.name} />
                </span>
            </Header>
            <Problems row={row} problems={problems} />
            <Hardware row={row} info={info} gateway={gateway} />
            <GpuMemory node={row.node} pool={row.pool} />
            <Models row={row} />
            <Usage row={row} />
            <Jobs node={row.node} />
            <div className="flex flex-col gap-4 border-t pt-panel-gap">
                <Versions node={row.node} coordinator={coordinator} />
                <MachineActions row={row} />
            </div>
        </>
    );
}

function GatewayBody({ gateway }: { gateway: GatewayInfo }) {
    const items: Spec[] = [
        {
            label: "Address",
            value: gateway.address ? (
                <span className="font-mono">{gateway.address}</span>
            ) : (
                "Not reported"
            ),
        },
        { label: "Zone", value: gateway.zone ?? "None" },
        {
            label: "Last check-in",
            value: (
                <Tip tip={exactTime(gateway.seen_at)}>
                    <span className="cursor-default">{relativeTime(gateway.seen_at)}</span>
                </Tip>
            ),
        },
        { label: "Started", value: <When value={gateway.started_at} /> },
        {
            label: "Config",
            value: gateway.current ? "The coordinator's latest" : "Behind the coordinator's latest",
        },
        { label: "Answers", value: plural(gateway.routes, "model name") },
    ];
    return (
        <>
            <Header title={gateway.host}>
                <GatewayState gateway={gateway} />
                <Badge variant="outline">Gateway</Badge>
            </Header>
            <section aria-label="Gateway" className="flex flex-col gap-4 rounded-md border p-4">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-sm text-muted-foreground">Gateway</span>
                    <span className="text-lg font-medium">Answers /v1 requests</span>
                </div>
                <SpecGrid items={items} />
            </section>
            <p className="text-sm text-muted-foreground">
                {gateway.online
                    ? "Checks in every 10 s and on each config change."
                    : "No check-in for 90 s. Check that minibrain gateway runs here and reaches the coordinator."}
            </p>
        </>
    );
}

export function MachineSheet({
    row,
    gateway,
    gateways,
    coordinator,
    info,
    problems,
    onClose,
}: {
    row: MachineRow | null;
    gateway: GatewayInfo | null;
    gateways: GatewayInfo[];
    coordinator: Record<string, string>;
    info: InfrastructureInfo | undefined;
    problems: Problem[];
    onClose: () => void;
}) {
    const popup = useRef<HTMLDivElement>(null);
    const beside = row ? gateways.find((item) => item.machine === row.node.id) : undefined;
    return (
        <Sheet open={row !== null || gateway !== null} onOpenChange={(open) => !open && onClose()}>
            <SheetContent
                ref={popup}
                initialFocus={popup}
                className="flex flex-col gap-panel-gap overflow-y-auto sm:max-w-xl"
            >
                {row && (
                    <MachineBody
                        row={row}
                        coordinator={coordinator}
                        info={info}
                        problems={problems}
                        gateway={beside}
                    />
                )}
                {!row && gateway && <GatewayBody gateway={gateway} />}
            </SheetContent>
        </Sheet>
    );
}
