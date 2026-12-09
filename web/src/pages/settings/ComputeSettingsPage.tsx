import { IconBell, IconCoins, IconCpu, IconServer } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Link,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SettingsGroup,
    SettingsRow,
} from "obp-ui";
import { api, unwrap } from "~/api/client";
import { type InstallInfo, useInstallInfo } from "~/api/installQueries";
import type { components } from "~/api/schema";
import { NumberSettingRow } from "~/components/NumberSettingRow";
import { PolicyNumberRow, PolicySwitchRow, usePolicies } from "~/components/PolicyNumberRow";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { DOCS_URL } from "~/components/navigation";
import { CURRENCIES } from "~/lib/cost";
import { count } from "~/lib/format";
import { Row, Text } from "~/pages/settings/InstallSettingsPage";
import { COMPUTE } from "~/pages/settings/settingsIndex";

const PRICES = COMPUTE.prices;

const ALERTS = COMPUTE.resourceAlerts;

const GPUS = COMPUTE.gpus;

const POOLS = COMPUTE.pools;

const ALERT_ROWS = [
    "coordinator_busy_percent",
    "coordinator_busy_minutes",
    "coordinator_disk_free_gb",
    "coordinator_api_p95_ms",
];

type PoolPrice = components["schemas"]["PoolPrice"];

type PricesUpdate = components["schemas"]["DevicePricesUpdate"];

const PRICES_KEY = ["compute", "prices"] as const;

const MAX_HOURLY_PRICE = 1_000_000;

function useSavePrices() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (body: PricesUpdate) => unwrap(api.PUT("/api/compute/prices", { body })),
        onSuccess: async (saved) => {
            client.setQueryData(PRICES_KEY, saved);
            await client.invalidateQueries({
                predicate: (query) => query.queryKey[0] !== "compute",
            });
        },
    });
}

function CurrencyRow({ value, locked }: { value: string | undefined; locked?: string | null }) {
    const save = useSavePrices();
    const choices = value && !CURRENCIES.includes(value) ? [value, ...CURRENCIES] : CURRENCIES;
    return (
        <SettingsRow
            id="price-currency"
            anchor={PRICES.settings.currency.anchor}
            label={PRICES.settings.currency.label}
            description={PRICES.settings.currency.description}
            error={errorMessage(save.error)}
            disabled={Boolean(locked)}
            control={
                locked ? (
                    <>
                        <span>{value}</span>
                        <SourceBadge source={locked} />
                    </>
                ) : (
                    <Select
                        value={value ?? "USD"}
                        onValueChange={(next) => save.mutate({ currency: String(next) })}
                    >
                        <SelectTrigger
                            id="price-currency"
                            aria-describedby="price-currency-description"
                            className="w-32"
                        >
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            {choices.map((code) => (
                                <SelectItem key={code} value={code}>
                                    {code}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                )
            }
        />
    );
}

function poolDescription(pool: PoolPrice): string {
    const machines = pool.accelerators.length
        ? pool.accelerators.join("; ")
        : "No machine reports here now";
    return `${machines}. 0 shows GPU time instead of cost.`;
}

function PoolPriceRow({ pool, currency }: { pool: PoolPrice; currency: string }) {
    const save = useSavePrices();
    return (
        <NumberSettingRow
            id={`price-${pool.pool}`}
            label={
                <>
                    {"Pool "}
                    <PoolLink name={pool.pool} />
                </>
            }
            description={poolDescription(pool)}
            value={pool.hourly_price ?? 0}
            min={0}
            max={MAX_HOURLY_PRICE}
            step={0.1}
            largeStep={1}
            format={{ style: "currency", currency, maximumFractionDigits: 4 }}
            unit="per hour"
            groupClassName="w-36"
            locked={pool.locked}
            pending={save.isPending}
            error={save.error}
            onSave={(next, saved) =>
                save.mutate({ hourly: { [pool.pool]: next } }, { onSuccess: saved })
            }
        />
    );
}

function ComputePrices() {
    const prices = useQuery({
        queryKey: PRICES_KEY,
        queryFn: () => unwrap(api.GET("/api/compute/prices")),
    });
    const data = prices.data;
    return (
        <SettingsSection
            icon={IconCoins}
            anchor={PRICES.anchor}
            title={PRICES.title}
            description="Turns GPU time into cost. A pool without a price shows time."
            docs={`${DOCS_URL}/guides/training#compute-memory-and-cost`}
        >
            <ErrorLine error={prices.error} onRetry={prices.refetch} />
            <SettingsGroup>
                <CurrencyRow value={data?.currency} locked={data?.currency_locked} />
                {(data?.pools ?? []).map((pool) => (
                    <PoolPriceRow key={pool.pool} pool={pool} currency={data?.currency ?? "USD"} />
                ))}
            </SettingsGroup>
        </SettingsSection>
    );
}

function ResourceAlerts() {
    const policies = usePolicies();
    const byName = new Map((policies.data ?? []).map((policy) => [policy.name, policy]));
    return (
        <SettingsSection
            icon={IconBell}
            anchor={ALERTS.anchor}
            title={ALERTS.title}
            description="Notify admins when the coordinator's machine runs short."
            docs={`${DOCS_URL}/guides/monitoring#resource-alerts`}
        >
            <ErrorLine error={policies.error} onRetry={policies.refetch} />
            <SettingsGroup>
                {ALERT_ROWS.map((name) => {
                    const policy = byName.get(name);
                    return policy ? <PolicyNumberRow key={name} policy={policy} /> : null;
                })}
            </SettingsGroup>
        </SettingsSection>
    );
}

function GpuSharing() {
    const policies = usePolicies();
    const policy = (policies.data ?? []).find((item) => item.name === "gpu_sharing");
    return (
        <SettingsSection
            icon={IconCpu}
            anchor={GPUS.anchor}
            title={GPUS.title}
            description="NVIDIA only. Each engine and job takes a whole GPU unless shared."
            docs={`${DOCS_URL}/install/gpus#engines-and-jobs-on-one-machine`}
        >
            <ErrorLine error={policies.error} onRetry={policies.refetch} />
            <SettingsGroup>{policy && <PolicySwitchRow policy={policy} />}</SettingsGroup>
        </SettingsSection>
    );
}

function PoolsAndMachines({ compute }: { compute: InstallInfo["compute"] }) {
    return (
        <SettingsSection
            icon={IconServer}
            anchor={POOLS.anchor}
            title={POOLS.title}
            description="Pools, machines, workers and model servers this install sees."
            actions={
                <Button variant="outline" asChild>
                    <Link href="/infrastructure">
                        <IconServer />
                        Open Infrastructure
                    </Link>
                </Button>
            }
        >
            <SettingsGroup>
                <Row text={POOLS.settings.pools}>
                    <Text>{count(compute.pools)}</Text>
                </Row>
                <Row text={POOLS.settings.machines}>
                    <Text>{`${count(compute.machines_online)} of ${count(compute.machines)} online`}</Text>
                </Row>
                <Row text={POOLS.settings.workers} description={POOLS.settings.workers.description}>
                    <Text>{count(compute.workers_online)}</Text>
                </Row>
                <Row text={POOLS.settings.engines} description={POOLS.settings.engines.description}>
                    <Text>{count(compute.engines_online)}</Text>
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

export function ComputeSettingsPage() {
    const install = useInstallInfo();
    return (
        <SettingsLayout
            title="Compute"
            caption="Compute prices, GPU sharing, resource alerts, and the pools and machines this install sees."
        >
            <ErrorLine error={install.error} onRetry={install.refetch} />
            <SettingsSections>
                <ComputePrices />
                <GpuSharing />
                <ResourceAlerts />
                {install.data && <PoolsAndMachines compute={install.data.compute} />}
            </SettingsSections>
        </SettingsLayout>
    );
}
