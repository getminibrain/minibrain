import {
    IconCube,
    IconFolderLock,
    IconKey,
    IconLogin,
    IconRadar,
    IconScale,
    IconScript,
    IconShieldCheck,
    IconStopwatch,
    IconWorld,
    type TablerIcon,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Checkbox,
    Input,
    Label,
    Link,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SettingsGroup,
    SettingsRow,
    Switch,
} from "obp-ui";
import { type FormEvent, Fragment, type ReactNode, useState } from "react";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { QueryError } from "~/components/ErrorState";
import { PolicyLabel } from "~/components/PolicyLabel";
import { PolicyNumberRow, policyId } from "~/components/PolicyNumberRow";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { StatusText } from "~/components/models/StatusText";
import { AUDIT_PATH, auditHref } from "~/lib/audit";
import { AuditIntegrity, AuditRetention, RETENTION } from "~/pages/settings/AuditSettings";
import { EncryptionSettings } from "~/pages/settings/EncryptionSettings";
import { FolderListRow } from "~/pages/settings/FolderListRow";
import {
    type SettingsSection as IndexedSection,
    SECURITY,
    policyAnchor,
} from "~/pages/settings/settingsIndex";

type PolicyInfo = components["schemas"]["PolicyInfo"];

const POLICIES = ["policies"] as const;
const AUDIT = ["audit"] as const;
const POLICY_CHANGES = auditHref({ action: "policy.update" });
const INSTALL_PATH = "/settings/install";

type Policies = Map<string, PolicyInfo>;

type Group = {
    icon: TablerIcon;
    section: IndexedSection;
    description?: ReactNode;
    own?: (policies: Policies) => ReactNode;
};

const NESTED = new Set(["licences"]);

const GROUPS: Group[] = [
    {
        icon: IconWorld,
        section: SECURITY.network,
        description: "Which outside hosts this install may reach.",
    },
    {
        icon: IconScale,
        section: SECURITY.references,
        description: (
            <>
                {
                    "Whether held-out rows may go to OpenAI, Anthropic, Google, Amazon Bedrock or another API to compare. The models and their keys are under "
                }
                <Link href="/settings/reference-models" className="text-primary hover:underline">
                    Reference models
                </Link>
                {"."}
            </>
        ),
    },
    {
        icon: IconCube,
        section: SECURITY.models,
        description:
            "Which models may be downloaded or imported, by source, licence and file format.",
    },
    {
        icon: IconFolderLock,
        section: SECURITY.data,
        description: "Server folders that data sources may read.",
    },
    { icon: IconLogin, section: SECURITY.signIn, description: "Applies when accounts are on." },
    {
        icon: IconKey,
        section: SECURITY.requestLogs,
        description:
            "Every /v1 call's time, model, version, key, status, latency, tokens and response ID are always logged; they hold no content.",
    },
    {
        icon: IconScript,
        section: SECURITY.auditExport,
        description: (
            <>
                {"Sealed events go to your SIEM as RFC 5424 syslog. Browse them in the "}
                <Link href={AUDIT_PATH} className="text-primary hover:underline">
                    audit log
                </Link>
                {"."}
            </>
        ),
    },
    { icon: IconShieldCheck, section: SECURITY.auditIntegrity, own: () => <AuditIntegrity /> },
    {
        icon: IconStopwatch,
        section: SECURITY.auditRetention,
        own: (policies) => {
            const policy = policies.get(RETENTION);
            return policy ? <AuditRetention policy={policy} /> : null;
        },
    },
    {
        icon: IconRadar,
        section: SECURITY.otel,
        description: (
            <>
                <ConfigText text="Prometheus scraping and JSON logs are set in minibrain.yaml; " />
                <Link href={INSTALL_PATH} className="text-primary hover:underline">
                    This install
                </Link>
                {" shows what is on."}
            </>
        ),
    },
];

function policyNames(section: IndexedSection): string[] {
    return Object.values(section.settings).flatMap((item) =>
        item.policy && !NESTED.has(item.policy) ? [item.policy] : [],
    );
}

const FORMATS: Record<string, Intl.NumberFormatOptions> = {
    siem_port: { maximumFractionDigits: 0, useGrouping: false },
};

const PLACEHOLDERS: Record<string, string> = {
    allowed_hosts: "hf-mirror.internal, s3.internal",
    data_folders: "/srv/exports",
    siem_host: "siem.internal",
    siem_ca_bundle: "/etc/minibrain/siem-ca.pem",
    otel_endpoint: "https://otel-collector.internal:4318",
    otel_headers: "Authorization=Bearer <token>, X-Scope-OrgID=acme",
    otel_service_name: "minibrain",
    otel_ca_bundle: "/etc/minibrain/collector-ca.pem",
    install_name: "Acme · production",
};

function asList(value: unknown): string[] {
    return Array.isArray(value) ? value.map(String) : [];
}

function display(policy: PolicyInfo | undefined, value: unknown): string {
    if (typeof value === "boolean") {
        return value ? "On" : "Off";
    }
    if (typeof value === "number" && policy?.unit) {
        return policy.unit === "%" ? `${value}%` : `${value} ${policy.unit}`;
    }
    const label = (item: string) =>
        policy?.choices.find((choice) => choice.value === item)?.label ?? item;
    if (Array.isArray(value)) {
        return value.length ? value.map((item) => label(String(item))).join(", ") : "None";
    }
    if (value === "" || value === null || value === undefined) {
        return "Not set";
    }
    return label(String(value));
}

function useChange(name: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (value: unknown) =>
            unwrap(
                api.PUT("/api/policies/{name}", { params: { path: { name } }, body: { value } }),
            ),
        onSuccess: async (policies) => {
            client.setQueryData(POLICIES, policies);
            await Promise.all([
                client.invalidateQueries({ queryKey: AUDIT }),
                client.invalidateQueries({ queryKey: ["catalog"] }),
            ]);
        },
    });
}

const EXPORT_FIELDS: Record<string, string> = {
    siem_host: "siem_protocol",
    siem_port: "siem_protocol",
    siem_ca_bundle: "siem_protocol",
    otel_endpoint: "otel_protocol",
    otel_headers: "otel_protocol",
    otel_service_name: "otel_protocol",
    otel_ca_bundle: "otel_protocol",
};

function exportOff(name: string, byName: Policies): string | undefined {
    const exporter = byName.get(EXPORT_FIELDS[name] ?? "");
    if (!exporter || exporter.value !== "off") {
        return undefined;
    }
    return `Off while ${exporter.label} is Off. Choose a protocol above to edit it; the value is kept.`;
}

function inactiveReason(name: string, byName: Policies): string | undefined {
    if (name in EXPORT_FIELDS) {
        return exportOff(name, byName);
    }
    const network = byName.get("network");
    if (name !== "allowed_hosts" || !network || network.value === "allowlist") {
        return undefined;
    }
    return `Off while Network is ${display(network, network.value)}. Choose Allowlist above to edit them; the list is kept.`;
}

function TextRow({ policy, inactive }: { policy: PolicyInfo; inactive?: string }) {
    const change = useChange(policy.name);
    const id = policyId(policy);
    const current =
        policy.kind === "list" ? asList(policy.value).join(", ") : String(policy.value ?? "");
    const [draft, setDraft] = useState<string | null>(null);
    const value = draft ?? current;
    const submit = (event: FormEvent) => {
        event.preventDefault();
        change.mutate(value, { onSuccess: () => setDraft(null) });
    };
    return (
        <form onSubmit={submit}>
            <SettingsRow
                id={id}
                anchor={policyAnchor(policy.name)}
                wide
                disabled={Boolean(inactive)}
                label={<PolicyLabel policy={policy} />}
                description={<ConfigText text={inactive ?? policy.description} />}
                error={errorMessage(change.error)}
                control={
                    <>
                        <Input
                            id={id}
                            value={value}
                            disabled={Boolean(inactive)}
                            aria-describedby={`${id}-description`}
                            onChange={(event) => setDraft(event.target.value)}
                            placeholder={PLACEHOLDERS[policy.name]}
                            maxLength={
                                policy.kind === "text" ? (policy.maximum ?? undefined) : undefined
                            }
                        />
                        {!inactive && draft !== null && draft !== current && (
                            <Button type="submit" loading={change.isPending}>
                                Save
                            </Button>
                        )}
                    </>
                }
            />
        </form>
    );
}

function HeadersRow({ policy, inactive }: { policy: PolicyInfo; inactive?: string }) {
    const change = useChange(policy.name);
    const id = policyId(policy);
    const names = asList(policy.value);
    const [draft, setDraft] = useState<string | null>(null);
    const submit = (event: FormEvent) => {
        event.preventDefault();
        change.mutate(draft ?? "", { onSuccess: () => setDraft(null) });
    };
    if (names.length > 0 && draft === null) {
        return (
            <SettingsRow
                id={id}
                anchor={policyAnchor(policy.name)}
                disabled={Boolean(inactive)}
                label={<PolicyLabel policy={policy} />}
                description={
                    <>
                        <ConfigText text={inactive ?? policy.description} />
                        <StatusText tone="success" className="mt-1 flex w-fit">
                            {`Set: ${names.join(", ")}`}
                        </StatusText>
                    </>
                }
                error={errorMessage(change.error)}
                control={
                    <>
                        <Button
                            variant="outline"
                            disabled={Boolean(inactive)}
                            onClick={() => setDraft("")}
                        >
                            Replace
                        </Button>
                        <Button
                            variant="ghost"
                            disabled={Boolean(inactive)}
                            loading={change.isPending}
                            onClick={() => change.mutate("")}
                        >
                            Clear
                        </Button>
                    </>
                }
            />
        );
    }
    return (
        <form onSubmit={submit}>
            <SettingsRow
                id={id}
                anchor={policyAnchor(policy.name)}
                wide
                disabled={Boolean(inactive)}
                label={<PolicyLabel policy={policy} />}
                description={<ConfigText text={inactive ?? policy.description} />}
                error={errorMessage(change.error)}
                control={
                    <>
                        <Input
                            id={id}
                            type="password"
                            autoComplete="off"
                            value={draft ?? ""}
                            disabled={Boolean(inactive)}
                            aria-describedby={`${id}-description`}
                            onChange={(event) => setDraft(event.target.value)}
                            placeholder={PLACEHOLDERS[policy.name]}
                        />
                        {draft && !inactive && (
                            <Button type="submit" loading={change.isPending}>
                                Save
                            </Button>
                        )}
                        {draft !== null && names.length > 0 && (
                            <Button variant="ghost" onClick={() => setDraft(null)}>
                                Cancel
                            </Button>
                        )}
                    </>
                }
            />
        </form>
    );
}

const OFF_WARNINGS: Record<string, string> = {
    engine_tls:
        "Prompts, answers and engine call tokens now cross the network in the clear to engines on other machines.",
};

function SwitchRow({ policy }: { policy: PolicyInfo }) {
    const change = useChange(policy.name);
    const id = policyId(policy);
    const warning = policy.value === false ? OFF_WARNINGS[policy.name] : undefined;
    return (
        <SettingsRow
            id={id}
            anchor={policyAnchor(policy.name)}
            toggle
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={policy.description} />}
            error={errorMessage(change.error)}
            control={
                <Switch
                    id={id}
                    checked={policy.value === true}
                    readOnly={change.isPending}
                    onCheckedChange={(checked) => change.mutate(checked)}
                />
            }
        >
            {warning && <p className="pb-2.5 text-warning">{warning}</p>}
        </SettingsRow>
    );
}

function ChoiceRow({ policy }: { policy: PolicyInfo }) {
    const change = useChange(policy.name);
    const id = policyId(policy);
    return (
        <SettingsRow
            id={id}
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={policy.description} />}
            error={errorMessage(change.error)}
            control={
                <Select
                    value={String(policy.value)}
                    onValueChange={(next) => change.mutate(String(next))}
                >
                    <SelectTrigger id={id} aria-describedby={`${id}-description`} className="w-60">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {policy.choices.map((choice) => (
                            <SelectItem key={choice.value} value={choice.value}>
                                {choice.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            }
        />
    );
}

function ChoiceListRow({ policy }: { policy: PolicyInfo }) {
    const change = useChange(policy.name);
    const chosen = new Set(asList(policy.value));
    const toggle = (item: string, on: boolean) =>
        change.mutate(
            policy.choices
                .map((choice) => choice.value)
                .filter((value) => (value === item ? on : chosen.has(value))),
        );
    return (
        <SettingsRow
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={policy.description} />}
            error={errorMessage(change.error)}
            control={null}
        >
            <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 pb-2.5 sm:grid-cols-2">
                {policy.choices.map((choice) => (
                    <Label key={choice.value} className="flex items-center gap-2 font-normal">
                        <Checkbox
                            checked={chosen.has(choice.value)}
                            readOnly={change.isPending}
                            onCheckedChange={(checked) => toggle(choice.value, checked === true)}
                        />
                        {choice.label}
                    </Label>
                ))}
            </div>
        </SettingsRow>
    );
}

function LockedRow({ policy }: { policy: PolicyInfo }) {
    return (
        <SettingsRow
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={policy.description} />}
            disabled
            control={
                <>
                    <span>{display(policy, policy.value)}</span>
                    <SourceBadge source={policy.source} />
                </>
            }
        />
    );
}

function FoldersRow({ policy }: { policy: PolicyInfo }) {
    const change = useChange(policy.name);
    return (
        <FolderListRow
            id={policyId(policy)}
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={policy.description} />}
            folders={asList(policy.value)}
            placeholder={PLACEHOLDERS[policy.name] ?? "/srv/exports"}
            saving={change.isPending}
            error={errorMessage(change.error)}
            onSave={(folders, done) => change.mutate(folders, { onSuccess: done })}
        />
    );
}

function PolicyRow({ policy, inactive }: { policy: PolicyInfo; inactive?: string }) {
    if (policy.locked) {
        return <LockedRow policy={policy} />;
    }
    if (policy.kind === "bool") {
        return <SwitchRow policy={policy} />;
    }
    if (policy.kind === "int") {
        return (
            <PolicyNumberRow policy={policy} format={FORMATS[policy.name]} inactive={inactive} />
        );
    }
    if (policy.kind === "choice") {
        return <ChoiceRow policy={policy} />;
    }
    if (policy.kind === "headers") {
        return <HeadersRow policy={policy} inactive={inactive} />;
    }
    if (policy.kind === "folders") {
        return <FoldersRow policy={policy} />;
    }
    if (policy.choices.length > 0) {
        return <ChoiceListRow policy={policy} />;
    }
    return <TextRow policy={policy} inactive={inactive} />;
}

function LicenceList({ policy }: { policy: PolicyInfo }) {
    const change = useChange(policy.name);
    const chosen = new Set(asList(policy.value));
    const toggle = (item: string, on: boolean) =>
        change.mutate(
            policy.choices
                .map((choice) => choice.value)
                .filter((value) => (value === item ? on : chosen.has(value))),
        );
    return (
        <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">{policy.label}</legend>
            {policy.locked && <SourceBadge source={policy.source} />}
            <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
                {policy.choices.map((choice) => (
                    <Label key={choice.value} className="flex items-center gap-2 font-normal">
                        <Checkbox
                            checked={chosen.has(choice.value)}
                            disabled={policy.locked}
                            readOnly={change.isPending}
                            onCheckedChange={(checked) => toggle(choice.value, checked === true)}
                        />
                        {choice.label}
                    </Label>
                ))}
            </div>
            {chosen.size === 0 && (
                <p className="text-warning">
                    No licence is allowed until you tick one, so every download is refused.
                </p>
            )}
            <ErrorLine error={change.error} />
        </fieldset>
    );
}

function LicencesRow({ mode, list }: { mode: PolicyInfo; list: PolicyInfo | undefined }) {
    const change = useChange(mode.name);
    const listChange = useChange("licences");
    const anyLicence = mode.value === "all";
    const switchTo = (any: boolean) =>
        change.mutate(any ? "all" : "selected", {
            onSuccess: () => {
                const empty = Array.isArray(list?.value) && list.value.length === 0;
                if (!any && list && empty && !list.locked) {
                    listChange.mutate(
                        list.choices
                            .filter((choice) => choice.use === "commercial")
                            .map((choice) => choice.value),
                    );
                }
            },
        });
    return (
        <SettingsRow
            id="licence-any"
            anchor={SECURITY.models.settings.licenceMode.anchor}
            toggle
            disabled={mode.locked}
            label={SECURITY.models.settings.licenceMode.label}
            description={
                anyLicence
                    ? "Includes non-commercial and custom terms we have not reviewed. Check each model's licence yourself."
                    : SECURITY.models.settings.licenceMode.description
            }
            error={errorMessage(change.error ?? listChange.error)}
            control={
                <>
                    <Switch
                        id="licence-any"
                        checked={anyLicence}
                        disabled={mode.locked}
                        readOnly={change.isPending}
                        onCheckedChange={(checked) => switchTo(checked === true)}
                    />
                    {mode.locked && <SourceBadge source={mode.source} />}
                </>
            }
        >
            {!anyLicence && list && (
                <div className="pb-2.5">
                    <LicenceList policy={list} />
                </div>
            )}
        </SettingsRow>
    );
}

export function SecurityPage() {
    const policies = useQuery({
        queryKey: POLICIES,
        queryFn: () => unwrap(api.GET("/api/policies")),
    });
    const byName: Policies = new Map((policies.data ?? []).map((policy) => [policy.name, policy]));
    return (
        <SettingsLayout
            title="Security"
            caption="Install-wide policies: network, sign-in, request logs, the audit log, exports and encryption."
        >
            {policies.data ? (
                <ErrorLine error={policies.error} onRetry={policies.refetch} />
            ) : (
                <QueryError heading="h2" error={policies.error} retry={policies.refetch} />
            )}
            <SettingsSections>
                {policies.data &&
                    GROUPS.map((group) =>
                        group.own ? (
                            <Fragment key={group.section.anchor}>{group.own(byName)}</Fragment>
                        ) : (
                            <SettingsSection
                                key={group.section.anchor}
                                icon={group.icon}
                                anchor={group.section.anchor}
                                title={group.section.title}
                                description={group.description}
                            >
                                <SettingsGroup>
                                    {policyNames(group.section).map((name) => {
                                        const policy = byName.get(name);
                                        if (!policy) {
                                            return null;
                                        }
                                        return name === "licence_mode" ? (
                                            <LicencesRow
                                                key={name}
                                                mode={policy}
                                                list={byName.get("licences")}
                                            />
                                        ) : (
                                            <PolicyRow
                                                key={name}
                                                policy={policy}
                                                inactive={inactiveReason(name, byName)}
                                            />
                                        );
                                    })}
                                </SettingsGroup>
                            </SettingsSection>
                        ),
                    )}
                {policies.data && <EncryptionSettings />}
                <p className="text-sm text-muted-foreground">
                    {"Every change on this page is recorded in the "}
                    <Link href={POLICY_CHANGES} className="text-primary hover:underline">
                        audit log
                    </Link>
                    {", with who made it and when."}
                </p>
            </SettingsSections>
        </SettingsLayout>
    );
}
