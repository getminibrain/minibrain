import { useRouterState } from "@tanstack/react-router";
import { TabNav, type TabNavItem } from "obp-ui";
import { useInfrastructure, usePools, useSystem } from "~/api/queries";
import type { components } from "~/api/schema";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, Page, PanelSections } from "~/components/Section";
import { useCan } from "~/lib/access";
import { AddMachine } from "./infrastructure/AddMachine";
import { JoinRequests } from "./infrastructure/JoinRequests";
import { MachinesTab } from "./infrastructure/MachinesTab";
import { SetupDiagram } from "./infrastructure/SetupDiagram";
import { StorageTab } from "./infrastructure/StorageTab";
import type { InfrastructureInfo, PoolInfo } from "./infrastructure/parts";

type SystemInfo = components["schemas"]["SystemInfo"];

const MACHINES = "/infrastructure";
const STORAGE = "/infrastructure/storage";
const SETUP = "/infrastructure/setup";

const SECTIONS: TabNavItem[] = [
    { label: "Machines", href: MACHINES },
    { label: "Storage", href: STORAGE },
    { label: "Setup", href: SETUP },
];

function sectionOf(pathname: string): string {
    return (
        SECTIONS.find((item) => item.href !== MACHINES && item.href === pathname)?.href ?? MACHINES
    );
}

function SetupTab({
    info,
    pools,
    system,
}: {
    info: InfrastructureInfo | undefined;
    pools: PoolInfo[];
    system: SystemInfo | undefined;
}) {
    return (
        <PanelSections>
            <SetupDiagram info={info} pools={pools} loops={system?.loops} />
        </PanelSections>
    );
}

export function InfrastructurePage() {
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    const system = useSystem();
    const { data, error } = system;
    const pools = usePools();
    const infrastructure = useInfrastructure();
    const coordinator =
        (pools.data ?? [])
            .flatMap((pool) => pool.nodes)
            .find((node) => node.roles.includes("coordinator"))?.versions ?? {};
    const active = sectionOf(pathname);
    const can = useCan();
    const adds = can.admin && active === MACHINES;
    return (
        <Page wide>
            <PageHeader
                title="Infrastructure"
                caption="Where minibrain runs and where it keeps its data."
                actions={adds ? <AddMachine pools={pools.data ?? []} /> : undefined}
            />
            <TabNav label="Infrastructure pages" tabs={SECTIONS} />
            <ErrorLine
                error={
                    error ??
                    (active === MACHINES && !pools.data ? null : pools.error) ??
                    infrastructure.error
                }
                onRetry={() =>
                    Promise.all([system.refetch(), pools.refetch(), infrastructure.refetch()])
                }
            />
            {active === MACHINES && (
                <PanelSections>
                    {can.admin && <JoinRequests pools={pools.data ?? []} />}
                    <MachinesTab
                        pools={pools.data ?? []}
                        coordinator={coordinator}
                        info={infrastructure.data}
                        loading={pools.isLoading}
                        error={pools.data ? null : pools.error}
                        retry={pools.refetch}
                    />
                </PanelSections>
            )}
            {active === STORAGE && (
                <StorageTab
                    info={infrastructure.data}
                    pools={pools.data ?? []}
                    poolsLoading={pools.isLoading}
                />
            )}
            {active === SETUP && (
                <SetupTab info={infrastructure.data} pools={pools.data ?? []} system={data} />
            )}
        </Page>
    );
}
