import { IconSitemap } from "@tabler/icons-react";
import { Link } from "obp-ui";
import type { ReactNode } from "react";
import { poolHref } from "~/components/PoolLink";
import { PanelSection } from "~/components/Section";
import { SkeletonBar } from "~/components/Skeletons";
import { plural } from "~/lib/format";
import { gpuCount } from "./fleet";
import { type InfrastructureInfo, OnlineCount, type PoolInfo, type StoreInfo } from "./parts";

const SETUPS: Record<InfrastructureInfo["setup"], { title: string; body: string }> = {
    one_machine: {
        title: "One machine",
        body: "The coordinator, the gateway, the worker and engines all run here, with SQLite and local folders.",
    },
    remote_gpus: {
        title: "Local coordinator, remote GPUs",
        body: "The coordinator, the gateway and a worker run here; workers on other machines join pools and check in with the coordinator.",
    },
    distributed: {
        title: "Distributed",
        body: "Separate services: coordinators share a Postgres database, and gateways and GPU pools scale on their own.",
    },
};

const LOOPS: Record<string, string> = {
    single: "Runs here",
    leader: "Runs here (leader)",
    standby: "Standby",
};

const DATABASES: Record<StoreInfo["kind"], string> = {
    sqlite: "SQLite",
    postgres: "Postgres",
    folder: "Folder",
    s3: "S3 bucket",
};

const WORKLOADS: Record<string, string> = {
    serving: "Serves models",
    training: "Trains models",
    "serving,training": "Serves and trains",
};

const COLUMNS =
    "grid min-w-[54rem] grid-cols-[minmax(15rem,20rem)_minmax(5rem,1fr)_minmax(10rem,15rem)_minmax(5rem,1fr)_minmax(18rem,25rem)] gap-y-2";

function databaseOf(info: InfrastructureInfo): string {
    const database = info.stores.find(
        (store) => store.kind === "sqlite" || store.kind === "postgres",
    );
    return database ? DATABASES[database.kind] : "Not reported";
}

function filesOf(info: InfrastructureInfo): string {
    const files = info.stores.filter((store) => store.kind === "folder" || store.kind === "s3");
    if (files.length === 0) {
        return "Not reported";
    }
    return files.every((store) => store.kind === "s3")
        ? "S3 bucket"
        : files.some((store) => store.kind === "s3")
          ? "Folders and S3"
          : "Folders on the coordinator";
}

function workloadsOf(pool: PoolInfo): string {
    const kinds = [...(pool.workloads ?? ["serving", "training"])].sort().join(",");
    return WORKLOADS[kinds] ?? WORKLOADS["serving,training"];
}

function Heading({ children }: { children: ReactNode }) {
    return <h3 className="text-sm text-muted-foreground">{children}</h3>;
}

function Card({
    title,
    detail,
    children,
}: {
    title: ReactNode;
    detail?: ReactNode;
    children?: ReactNode;
}) {
    return (
        <div className="flex min-w-0 flex-col gap-2 rounded-lg border bg-card px-3 py-2.5">
            <span className="flex min-w-0 flex-col">
                <span className="truncate font-medium">{title}</span>
                {detail}
            </span>
            {children}
        </div>
    );
}

type Fact = { label: string; value: string };

function Facts({ rows }: { rows: Fact[] }) {
    return (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            {rows.map((row) => (
                <div key={row.label} className="contents">
                    <dt className="text-muted-foreground">{row.label}</dt>
                    <dd className="min-w-0 truncate text-right">{row.value}</dd>
                </div>
            ))}
        </dl>
    );
}

function Connector({ label }: { label: string }) {
    return (
        <div className="flex min-w-0 flex-col items-center justify-center gap-0.5 self-center px-2">
            <span className="text-sm whitespace-nowrap text-muted-foreground">{label}</span>
            <span aria-hidden="true" className="flex w-full items-center">
                <span className="h-px flex-1 bg-border" />
                <span className="size-0 border-y-4 border-l-6 border-y-transparent border-l-border" />
            </span>
        </div>
    );
}

function MainCard({
    info,
    loops,
}: {
    info: InfrastructureInfo | undefined;
    loops: string | undefined;
}) {
    const host = info ? (
        <span title={info.host} className="truncate font-mono text-sm text-muted-foreground">
            {info.host}
        </span>
    ) : (
        <SkeletonBar small className="w-36" />
    );
    return (
        <Card title="coordinator" detail={host}>
            {info ? (
                <Facts
                    rows={[
                        { label: "Database", value: databaseOf(info) },
                        { label: "Files", value: filesOf(info) },
                        { label: "Background loops", value: LOOPS[loops ?? "single"] },
                    ]}
                />
            ) : (
                <div className="flex flex-col gap-1.5">
                    <SkeletonBar small className="w-40" />
                    <SkeletonBar small className="w-32" />
                </div>
            )}
        </Card>
    );
}

function GatewayCard({ separate }: { separate: boolean }) {
    return (
        <Card title="gateway">
            <span className="text-sm text-muted-foreground">
                {separate ? "Runs on its own" : "Runs inside the coordinator"}
            </span>
        </Card>
    );
}

function PoolCard({ pool }: { pool: PoolInfo }) {
    const gpus = pool.nodes.reduce((sum, node) => sum + gpuCount(node), 0);
    return (
        <li className="relative py-1 pl-6 before:absolute before:top-1/2 before:left-0 before:h-px before:w-6 before:bg-border after:absolute after:top-0 after:bottom-0 after:left-0 after:w-px after:bg-border first:after:top-1/2 last:after:bottom-1/2 only:after:hidden">
            <Link
                href={poolHref(pool.name)}
                className="flex min-w-0 flex-col gap-1 rounded-lg border bg-card px-3 py-2.5 hover:bg-accent"
            >
                <span className="flex min-w-0 items-baseline justify-between gap-3">
                    <span className="truncate font-medium">{pool.name}</span>
                    <span className="shrink-0 text-sm text-muted-foreground">
                        {workloadsOf(pool)}
                    </span>
                </span>
                <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-muted-foreground tabular-nums">
                    <OnlineCount nodes={pool.nodes} />
                    <span>{gpus > 0 ? plural(gpus, "GPU") : "No GPU"}</span>
                    <span>{plural(pool.engines.length, "engine")}</span>
                </span>
            </Link>
        </li>
    );
}

export function SetupDiagram({
    info,
    pools,
    loops,
}: {
    info: InfrastructureInfo | undefined;
    pools: PoolInfo[];
    loops: string | undefined;
}) {
    const setup = info ? SETUPS[info.setup] : null;
    const separate = info?.setup === "distributed";
    return (
        <PanelSection
            icon={IconSitemap}
            title="Setup"
            description={
                setup ? `${setup.title}. ${setup.body}` : <SkeletonBar small className="w-96" />
            }
        >
            <div className="overflow-x-auto">
                <div className={COLUMNS}>
                    <Heading>Runs the platform</Heading>
                    <span />
                    <Heading>Takes your apps' calls</Heading>
                    <span />
                    <Heading>{`Does the work · ${plural(pools.length, "pool")}`}</Heading>
                    <div className="self-center">
                        <MainCard info={info} loops={loops} />
                    </div>
                    <Connector label={separate ? "configures" : "hosts"} />
                    <div className="self-center">
                        <GatewayCard separate={separate} />
                    </div>
                    <Connector label="/v1 calls" />
                    <ul className="flex min-w-0 flex-col self-center">
                        {pools.map((pool) => (
                            <PoolCard key={pool.name} pool={pool} />
                        ))}
                    </ul>
                </div>
            </div>
        </PanelSection>
    );
}
