import { IconBell, IconBook2, IconCoins, IconCpu, IconScale } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SettingsGroup,
    SettingsRow,
    Switch,
} from "obp-ui";
import { useState } from "react";
import { api, unwrap } from "~/api/client";
import { keys, useAllModels, useCatalog, useJudgeSetting } from "~/api/queries";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { JudgeItems, judgeBases, useJudgePick } from "~/components/JudgeOptions";
import { NumberSettingRow } from "~/components/NumberSettingRow";
import { PolicyNumberRow, PolicySwitchRow, usePolicies } from "~/components/PolicyNumberRow";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { CURRENCIES } from "~/lib/cost";
import { relativeTime } from "~/lib/time";
import { useModelsRefresh } from "./models/dialogs";
import { GENERAL } from "./settings/settingsIndex";

const CATALOGUE = GENERAL.catalogue;
const PRICES = GENERAL.prices;
const JUDGE = GENERAL.judge;
const ALERTS = GENERAL.resourceAlerts;
const GPUS = GENERAL.gpus;
const ALERT_ROWS = [
    "coordinator_busy_percent",
    "coordinator_busy_minutes",
    "coordinator_disk_free_gb",
    "coordinator_api_p95_ms",
];
const OWN_BASE = "own-base";

type Catalog = components["schemas"]["CatalogResponse"];

function catalogueHost(url: string | undefined): string {
    try {
        return url ? new URL(url).host : "getminibrain.com";
    } catch {
        return url ?? "getminibrain.com";
    }
}

function catalogueState(data: Catalog | undefined): string {
    const check = data?.catalog_check;
    if (!data) {
        return "";
    }
    if (check?.outcome === "unreachable") {
        return `${check.text}. Last tried ${relativeTime(check.at)}.`;
    }
    if (check?.outcome === "failed") {
        return `The last check, ${relativeTime(check.at)}, failed: ${check.text}. The catalogue bundled with this release stays in use.`;
    }
    if (data.synced_at) {
        return `${check?.text ?? "Updated"}. Checked ${relativeTime(data.synced_at)}.`;
    }
    return "Using the catalogue bundled with this release.";
}

function ModelCatalogue() {
    const refresh = useModelsRefresh();
    const catalog = useCatalog();
    const settings = useQuery({
        queryKey: ["catalog", "settings"],
        queryFn: () => unwrap(api.GET("/api/catalog/settings")),
    });
    const [dailyOn, setDailyOn] = useState<boolean | null>(null);
    const sync = useMutation({
        mutationFn: () => unwrap(api.POST("/api/catalog/sync")),
        onSuccess: refresh,
    });
    const daily = useMutation({
        mutationFn: (value: boolean) =>
            unwrap(api.PUT("/api/catalog/settings", { body: { daily_sync: value } })),
    });
    const data = catalog.data;
    const syncing = data?.sync_job && ["queued", "running"].includes(data.sync_job.status);
    const dailyLocked = settings.data?.daily_sync_locked;
    const refusal = data?.catalog_refusal;
    return (
        <SettingsSection
            icon={IconBook2}
            anchor={CATALOGUE.anchor}
            title={CATALOGUE.title}
            description={
                <>
                    {
                        "The models Discover lists, with their sizes, licences and tasks. Updates come from "
                    }
                    <span title={data?.catalog_url}>{catalogueHost(data?.catalog_url)}</span>
                    {"."}
                </>
            }
        >
            <SettingsGroup>
                <SettingsRow
                    anchor={CATALOGUE.settings.catalogueUpdates.anchor}
                    label={CATALOGUE.settings.catalogueUpdates.label}
                    description={
                        <ConfigText
                            text={
                                refusal
                                    ? `${refusal}. ${catalogueState(data)}`
                                    : catalogueState(data)
                            }
                        />
                    }
                    error={errorMessage(sync.error)}
                    control={
                        <Button
                            variant="outline"
                            onClick={() => sync.mutate()}
                            disabled={Boolean(refusal)}
                            loading={Boolean(syncing) || sync.isPending}
                        >
                            Check for updates
                        </Button>
                    }
                />
                <SettingsRow
                    id="daily-sync-switch"
                    anchor={CATALOGUE.settings.dailySync.anchor}
                    toggle
                    disabled={Boolean(refusal) || Boolean(dailyLocked)}
                    label={CATALOGUE.settings.dailySync.label}
                    description={
                        refusal
                            ? "Off while this install cannot reach the catalogue address."
                            : CATALOGUE.settings.dailySync.description
                    }
                    error={errorMessage(daily.error)}
                    control={
                        <>
                            <Switch
                                id="daily-sync-switch"
                                checked={dailyOn ?? settings.data?.daily_sync ?? false}
                                disabled={Boolean(refusal) || Boolean(dailyLocked)}
                                readOnly={daily.isPending}
                                onCheckedChange={(next) => {
                                    setDailyOn(next);
                                    daily.mutate(next);
                                }}
                            />
                            {dailyLocked && <SourceBadge source={dailyLocked} />}
                        </>
                    }
                />
            </SettingsGroup>
        </SettingsSection>
    );
}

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
            description="Scoring measures GPU time per request and training counts GPU-hours. A price per hour turns them into cost per 1M tokens and the cost of each run; without one, Evaluations, model cards and training runs show the time."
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
            description="When the coordinator's machine is short of resources, admins get a notification in the bell. Machines in training and serving pools are meant to be busy and never raise one."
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
            description="On machines with NVIDIA GPUs, every engine and every training, scoring, judging or export job takes a whole idle GPU unless sharing is on. Apple silicon and the CPU are not affected."
        >
            <ErrorLine error={policies.error} onRetry={policies.refetch} />
            <SettingsGroup>{policy && <PolicySwitchRow policy={policy} />}</SettingsGroup>
        </SettingsSection>
    );
}

function JudgeModel() {
    const client = useQueryClient();
    const setting = useJudgeSetting();
    const models = useAllModels();
    const save = useMutation({
        mutationFn: (model: string | null) =>
            unwrap(api.PUT("/api/settings/judge", { body: { model } })),
        onSuccess: async (saved) => {
            client.setQueryData(keys.judge, saved);
            await client.invalidateQueries({ predicate: (query) => query.queryKey[0] === "model" });
        },
    });
    const bases = judgeBases(models.data, setting.data?.model);
    const value = save.isPending ? (save.variables ?? OWN_BASE) : (setting.data?.model ?? OWN_BASE);
    const pick = useJudgePick((next) => save.mutate(next === OWN_BASE ? null : next));
    return (
        <SettingsSection
            icon={IconScale}
            anchor={JUDGE.anchor}
            title={JUDGE.title}
            description="A judge scores free-text answers from 1 to 5 against a rubric, as its own job on this install, and says why. Chat assistants add a judge score once one is chosen; a model can pick its own on its page."
        >
            <SettingsGroup>
                <SettingsRow
                    id="judge-model-select"
                    anchor={JUDGE.settings.judgeModel.anchor}
                    label={JUDGE.settings.judgeModel.label}
                    description={JUDGE.settings.judgeModel.description}
                    error={errorMessage(save.error ?? setting.error)}
                    control={
                        <Select
                            value={value}
                            onValueChange={(next) => pick(String(next ?? OWN_BASE))}
                        >
                            <SelectTrigger id="judge-model-select" className="w-64">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                                <SelectItem
                                    value={OWN_BASE}
                                    description="No judge score unless a model turns it on"
                                >
                                    None chosen
                                </SelectItem>
                                <JudgeItems
                                    bases={bases}
                                    recommended={setting.data?.recommended ?? []}
                                />
                            </SelectContent>
                        </Select>
                    }
                />
            </SettingsGroup>
        </SettingsSection>
    );
}

export function SettingsPage() {
    return (
        <SettingsLayout
            title="General"
            caption="The model catalogue, compute prices, resource alerts, GPU sharing and the judge that scores free-text answers."
        >
            <SettingsSections>
                <ModelCatalogue />
                <ComputePrices />
                <ResourceAlerts />
                <GpuSharing />
                <JudgeModel />
            </SettingsSections>
        </SettingsLayout>
    );
}
