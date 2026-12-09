import { IconBook2, IconCube, IconScale } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, PickDialog, SettingsGroup, SettingsRow, Switch } from "obp-ui";
import { useState } from "react";
import { api, unwrap } from "~/api/client";
import { keys, useAllModels, useCatalog, useJudgeSetting } from "~/api/queries";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { judgeBases, judgeOptions, useJudgePick } from "~/components/JudgeOptions";
import { errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { DOCS_URL } from "~/components/navigation";
import { relativeTime } from "~/lib/time";
import { useModelsRefresh } from "~/pages/models/dialogs";
import { PoliciesError, PolicySection, usePolicyMap } from "~/pages/settings/PolicySections";
import { MODELS } from "~/pages/settings/settingsIndex";

const CATALOGUE = MODELS.catalogue;
const JUDGE = MODELS.judge;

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
            description={`Models Discover lists. Updates come from ${catalogueHost(data?.catalog_url)}.`}
            docs={`${DOCS_URL}/guides/models#browse-the-catalogue`}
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
            description="Scores free-text answers 1 to 5 against a rubric, on this install."
            docs={`${DOCS_URL}/guides/evaluation#how-its-scored`}
        >
            <SettingsGroup>
                <SettingsRow
                    id="judge-model-select"
                    anchor={JUDGE.settings.judgeModel.anchor}
                    label={JUDGE.settings.judgeModel.label}
                    description={JUDGE.settings.judgeModel.description}
                    error={errorMessage(save.error ?? setting.error)}
                    control={
                        <PickDialog
                            id="judge-model-select"
                            title="Choose the judge"
                            className="w-64"
                            value={value}
                            onChange={pick}
                            empty="No base matches."
                            options={judgeOptions(
                                {
                                    value: OWN_BASE,
                                    label: "None chosen",
                                    description: "No judge score unless a model turns it on",
                                },
                                bases,
                                setting.data?.recommended ?? [],
                            )}
                        />
                    }
                />
            </SettingsGroup>
        </SettingsSection>
    );
}

export function ModelsSettingsPage() {
    const { policies, byName } = usePolicyMap();
    return (
        <SettingsLayout
            title="Models"
            caption="Which models may be downloaded, the catalogue Discover lists and the judge that scores answers."
        >
            <PoliciesError policies={policies} />
            <SettingsSections>
                {policies.data && (
                    <PolicySection
                        icon={IconCube}
                        section={MODELS.downloads}
                        description="Which models may be downloaded or imported."
                        docs={`${DOCS_URL}/guides/models#licences-and-policies`}
                        byName={byName}
                    />
                )}
                <ModelCatalogue />
                <JudgeModel />
            </SettingsSections>
        </SettingsLayout>
    );
}
