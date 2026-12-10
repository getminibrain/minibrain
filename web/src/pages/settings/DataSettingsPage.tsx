import {
    IconArchive,
    IconFolderLock,
    IconLayoutRows,
    IconListCheck,
    IconUpload,
    IconUserShield,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { SettingsGroup, SettingsRow, Switch } from "obp-ui";
import { type ComponentProps, useState } from "react";
import { api, unwrap } from "~/api/client";
import { type DataSettings, dataKeys, useDataSettings } from "~/api/dataQueries";
import { NumberSettingRow } from "~/components/NumberSettingRow";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { DOCS_URL } from "~/components/navigation";
import { count } from "~/lib/format";
import { NamesLine, NamesModelControl, type NamesStatus } from "~/pages/settings/NamesModel";
import { PoliciesError, PolicySection, usePolicyMap } from "~/pages/settings/PolicySections";
import { DATA, type Setting } from "~/pages/settings/settingsIndex";

type NumberKey = "row_limit" | "keep_versions" | "min_label_rows" | "upload_gib";

const WHOLE: Intl.NumberFormatOptions = { maximumFractionDigits: 0 };
const PERCENT: Intl.NumberFormatOptions = { style: "percent", maximumFractionDigits: 0 };
type CheckName = NonNullable<DataSettings["checks_off"]>[number];

const TEXT = DATA.checks.settings;

const CHECKS: { name: CheckName; text: Setting }[] = [
    { name: "duplicates", text: TEXT.duplicates },
    { name: "conflicts", text: TEXT.conflicts },
    { name: "balance", text: TEXT.balance },
    { name: "leakage", text: TEXT.leakage },
    { name: "length", text: TEXT.length },
    { name: "personal_data", text: TEXT.personalData },
    { name: "near_duplicates", text: TEXT.nearDuplicates },
];

function useSaveSettings() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (body: Partial<DataSettings>) =>
            unwrap(api.PUT("/api/settings/data", { body })),
        onSuccess: async (saved) => {
            client.setQueryData(dataKeys.settings, saved);
            await Promise.all([
                client.invalidateQueries({ queryKey: ["datasets"] }),
                client.invalidateQueries({ queryKey: ["infrastructure"] }),
            ]);
        },
    });
}

function NumberSetting({
    id,
    field,
    value,
    ...props
}: Omit<
    ComponentProps<typeof NumberSettingRow>,
    "pending" | "error" | "onSave" | "value" | "format"
> & {
    field: NumberKey;
    value: number | undefined;
}) {
    const save = useSaveSettings();
    return (
        <NumberSettingRow
            id={id}
            value={value}
            format={WHOLE}
            pending={save.isPending}
            error={save.error}
            onSave={(next, saved) => save.mutate({ [field]: next }, { onSuccess: saved })}
            {...props}
        />
    );
}

function MajorityShare({ value, locked }: { value: number | undefined; locked?: string }) {
    const save = useSaveSettings();
    return (
        <NumberSettingRow
            id="majority-share-field"
            anchor={TEXT.majorityShare.anchor}
            label={TEXT.majorityShare.label}
            description={TEXT.majorityShare.description}
            value={value}
            min={0.5}
            max={1}
            step={0.01}
            largeStep={0.1}
            format={PERCENT}
            locked={locked}
            pending={save.isPending}
            error={save.error}
            onSave={(next, saved) => save.mutate({ majority_share: next }, { onSuccess: saved })}
        />
    );
}

function PersonalData({ names }: { names: NamesStatus | undefined }) {
    const text = DATA.personalData.settings.namesModel;
    return (
        <SettingsSection
            icon={IconUserShield}
            anchor={DATA.personalData.anchor}
            title={DATA.personalData.title}
            description="Names and places need a names model; emails, phones, cards and IBANs do not."
            docs="https://getminibrain.com/docs/build/data#personal-data"
        >
            <SettingsGroup>
                <SettingsRow
                    anchor={text.anchor}
                    label={text.label}
                    description={names ? <NamesLine names={names} /> : undefined}
                    control={names ? <NamesModelControl names={names} /> : null}
                />
            </SettingsGroup>
        </SettingsSection>
    );
}

function ChecksSettings({ data }: { data: DataSettings | undefined }) {
    const save = useSaveSettings();
    const [changed, setChanged] = useState<CheckName | null>(null);
    const off = new Set(data?.checks_off ?? []);
    const locked = data?.locked?.checks_off;
    const toggle = (name: CheckName, on: boolean) => {
        setChanged(name);
        const next = new Set(off);
        if (on) {
            next.delete(name);
        } else {
            next.add(name);
        }
        save.mutate({ checks_off: [...next] });
    };
    return (
        <SettingsSection
            icon={IconListCheck}
            anchor={DATA.checks.anchor}
            title={DATA.checks.title}
            description="Run on every dataset version. Warnings never block training; an empty dataset or a single label stops the version from being saved."
        >
            <SettingsGroup>
                {CHECKS.map((check) => (
                    <SettingsRow
                        key={check.name}
                        id={`check-${check.name}`}
                        anchor={check.text.anchor}
                        toggle
                        disabled={Boolean(locked)}
                        label={check.text.label}
                        description={check.text.description}
                        error={changed === check.name ? errorMessage(save.error) : undefined}
                        control={
                            <>
                                <Switch
                                    id={`check-${check.name}`}
                                    checked={!off.has(check.name)}
                                    disabled={!data || Boolean(locked)}
                                    readOnly={save.isPending}
                                    onCheckedChange={(checked) => toggle(check.name, checked)}
                                />
                                {locked && <SourceBadge source={locked} />}
                            </>
                        }
                    />
                ))}
                <MajorityShare value={data?.majority_share} locked={data?.locked?.majority_share} />
                <NumberSetting
                    id="min-label-rows-field"
                    anchor={TEXT.minLabelRows.anchor}
                    label={TEXT.minLabelRows.label}
                    description={TEXT.minLabelRows.description}
                    value={data?.min_label_rows}
                    field="min_label_rows"
                    locked={data?.locked?.min_label_rows}
                    min={1}
                    max={100_000}
                />
            </SettingsGroup>
        </SettingsSection>
    );
}

export function DataSettingsPage() {
    const settings = useDataSettings();
    const data = settings.data;
    const { policies, byName } = usePolicyMap();
    return (
        <SettingsLayout
            title="Data"
            caption="Personal data, how large uploads and dataset versions may be, how long they are kept, the checks they pass and the server folders sources may read."
        >
            <ErrorLine error={settings.error} onRetry={settings.refetch} />
            <PoliciesError policies={policies} />
            <SettingsSections>
                <PersonalData names={data?.names} />
                <SettingsSection
                    icon={IconUpload}
                    anchor={DATA.uploadSize.anchor}
                    title={DATA.uploadSize.title}
                    description="An upload stops when it passes this size, or when it would leave less than 1 GB free on the disk that holds uploads."
                >
                    <SettingsGroup>
                        <NumberSetting
                            id="upload-gib-field"
                            anchor={DATA.uploadSize.settings.uploadGib.anchor}
                            label={DATA.uploadSize.settings.uploadGib.label}
                            description={`Default 10. ${DATA.uploadSize.settings.uploadGib.description}`}
                            value={data?.upload_gib}
                            field="upload_gib"
                            locked={data?.locked?.upload_gib}
                            min={1}
                            max={100_000}
                        />
                    </SettingsGroup>
                </SettingsSection>
                <SettingsSection
                    icon={IconLayoutRows}
                    anchor={DATA.versionSize.anchor}
                    title={DATA.versionSize.title}
                    description="Each dataset version copies the query's rows. A larger result is refused with a hint to filter or sample in the query."
                >
                    <SettingsGroup>
                        <NumberSetting
                            id="row-limit-field"
                            anchor={DATA.versionSize.settings.rowLimit.anchor}
                            label={DATA.versionSize.settings.rowLimit.label}
                            description={`Default ${count(200_000)}.`}
                            value={data?.row_limit}
                            field="row_limit"
                            locked={data?.locked?.row_limit}
                            min={100}
                            max={50_000_000}
                            step={1000}
                            largeStep={10_000}
                            groupClassName="w-36"
                        />
                    </SettingsGroup>
                </SettingsSection>
                <SettingsSection
                    icon={IconArchive}
                    anchor={DATA.versionRetention.anchor}
                    title={DATA.versionRetention.title}
                    description="Dataset versions a model version uses are always kept, and so is each dataset's latest. This sets how many versions no model uses stay per dataset."
                >
                    <SettingsGroup>
                        <NumberSetting
                            id="keep-versions-field"
                            anchor={DATA.versionRetention.settings.keepVersions.anchor}
                            label={DATA.versionRetention.settings.keepVersions.label}
                            description={`Default 5. ${DATA.versionRetention.settings.keepVersions.description}`}
                            value={data?.keep_versions}
                            field="keep_versions"
                            locked={data?.locked?.keep_versions}
                            min={0}
                            max={1000}
                        />
                    </SettingsGroup>
                </SettingsSection>
                <ChecksSettings data={data} />
                {policies.data && (
                    <PolicySection
                        icon={IconFolderLock}
                        section={DATA.folders}
                        description="Folders data sources may read."
                        docs={`${DOCS_URL}/build/data#add-a-source`}
                        byName={byName}
                    />
                )}
            </SettingsSections>
        </SettingsLayout>
    );
}
