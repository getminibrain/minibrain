import { IconChartBar, IconChartLine, IconEye, IconRadar } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    CodeBlock,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    SettingsGroup,
    SettingsRow,
    Switch,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { api, unwrap } from "~/api/client";
import { INSTALL_KEY, type InstallInfo, useInstallInfo } from "~/api/installQueries";
import { ConfigText } from "~/components/ConfigText";
import { Muted } from "~/components/Muted";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SourceBadge } from "~/components/SourceBadge";
import { When } from "~/components/When";
import { DOCS_URL } from "~/components/navigation";
import { Row, Text } from "~/pages/settings/InstallSettingsPage";
import { PoliciesError, PolicySection, usePolicyMap } from "~/pages/settings/PolicySections";
import { OBSERVABILITY } from "~/pages/settings/settingsIndex";

type Network = InstallInfo["network"];
type Usage = InstallInfo["usage"];

const USAGE_POLICY = "usage_statistics";
const USAGE = OBSERVABILITY.usage.settings;
const METRICS = OBSERVABILITY.metrics.settings;

const OFF_BY: Record<string, string> = {
    environment:
        "Turned off in the server's environment, by MINIBRAIN_TELEMETRY=0 or MINIBRAIN_OFFLINE=1.",
    "config file": "Turned off in minibrain.yaml.",
};

function usageText(usage: Usage, mode: Network["mode"]): string {
    if (usage.on) {
        return usage.notice;
    }
    if (!usage.switched_on) {
        return usage.locked
            ? (OFF_BY[usage.source] ?? "Turned off by configuration.")
            : "Turned off here. Turn it back on to send anonymous usage counts once a day.";
    }
    return mode === "offline"
        ? "On, but the Offline network policy keeps it from reaching getminibrain.com."
        : "On, but getminibrain.com is not on the Allowlist, so the counts stay here.";
}

function lastSentText(usage: Usage): string {
    if (!usage.sent_at) {
        return usage.on
            ? "Nothing sent yet. The first send goes about a minute after the coordinator starts, then once a day."
            : "Nothing sent from this install.";
    }
    return usage.delivered
        ? "The last send arrived. The next one is a day later."
        : "The last send did not arrive and was dropped. The next try is a day later.";
}

function Delivered({ usage }: { usage: Usage }) {
    if (!usage.sent_at) {
        return <Muted>Not sent yet</Muted>;
    }
    return usage.delivered ? (
        <Badge variant="success">Delivered</Badge>
    ) : (
        <Badge variant="warning">Dropped</Badge>
    );
}

function SentFact({ label, children }: { label: string; children: ReactNode }) {
    return (
        <div className="flex min-w-0 flex-col gap-1">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="flex min-h-6 min-w-0 items-center">{children}</dd>
        </div>
    );
}

function WhatIsSentDialog({
    usage,
    open,
    onOpenChange,
}: {
    usage: Usage;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-2xl">
                <DialogHeader>
                    <DialogTitle>What is sent</DialogTitle>
                    <DialogDescription>{lastSentText(usage)}</DialogDescription>
                </DialogHeader>
                <dl className="grid grid-cols-[8rem_minmax(0,1fr)_auto] gap-6 rounded-lg border px-4 py-3">
                    <SentFact label="Sent">
                        {usage.sent_at ? <When value={usage.sent_at} /> : <Muted>Never</Muted>}
                    </SentFact>
                    <SentFact label="To">
                        <span className="truncate font-mono">{usage.destination}</span>
                    </SentFact>
                    <SentFact label="Arrived">
                        <Delivered usage={usage} />
                    </SentFact>
                </dl>
                {usage.payload ? (
                    <CodeBlock
                        code={JSON.stringify(usage.payload, null, 2)}
                        language="json"
                        copyLabel="Copy the payload"
                        className="max-h-[min(28rem,50vh)] overflow-y-auto"
                    />
                ) : (
                    <p className="rounded-lg border px-4 py-3 text-muted-foreground">
                        The payload shows here, field for field, after the first send.
                    </p>
                )}
            </DialogContent>
        </Dialog>
    );
}

function useUsageChange() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (value: boolean) =>
            unwrap(
                api.PUT("/api/policies/{name}", {
                    params: { path: { name: USAGE_POLICY } },
                    body: { value },
                }),
            ),
        onSuccess: async (policies) => {
            client.setQueryData(["policies"], policies);
            await Promise.all([
                client.invalidateQueries({ queryKey: INSTALL_KEY }),
                client.invalidateQueries({ queryKey: ["auth"] }),
                client.invalidateQueries({ queryKey: ["audit"] }),
            ]);
        },
    });
}

function UsageStatistics({ info }: { info: InstallInfo }) {
    const usage = info.usage;
    const change = useUsageChange();
    const [showing, setShowing] = useState(false);
    const id = "policy-usage-statistics";
    return (
        <SettingsSection
            icon={IconChartBar}
            anchor={OBSERVABILITY.usage.anchor}
            title={OBSERVABILITY.usage.title}
            description="Anonymous feature counts for the minibrain developers."
            docs={usage.docs}
        >
            <SettingsGroup>
                <SettingsRow
                    id={usage.locked ? undefined : id}
                    anchor={USAGE.usageStatistics.anchor}
                    label={USAGE.usageStatistics.label}
                    toggle={!usage.locked}
                    disabled={usage.locked}
                    description={<ConfigText text={usageText(usage, info.network.mode)} />}
                    error={errorMessage(change.error)}
                    control={
                        usage.locked ? (
                            <>
                                <Text>{usage.switched_on ? "On" : "Off"}</Text>
                                <SourceBadge source={usage.source} />
                            </>
                        ) : (
                            <Switch
                                id={id}
                                checked={usage.switched_on}
                                readOnly={change.isPending}
                                onCheckedChange={(checked) => change.mutate(checked === true)}
                            />
                        )
                    }
                />
                <SettingsRow
                    anchor={USAGE.whatIsSent.anchor}
                    label={USAGE.whatIsSent.label}
                    description="Counts and ranges only; never prompts, data, names or addresses."
                    control={
                        <Button variant="outline" onClick={() => setShowing(true)}>
                            <IconEye />
                            Show what is sent
                        </Button>
                    }
                />
            </SettingsGroup>
            <WhatIsSentDialog usage={usage} open={showing} onOpenChange={setShowing} />
        </SettingsSection>
    );
}

function scrapeAccess(observability: InstallInfo["observability"]): string {
    const ways = [
        observability.metrics_token ? "a bearer token" : "",
        observability.metrics_addresses.length > 0
            ? `scrapes from ${observability.metrics_addresses.join(", ")}`
            : "",
    ].filter(Boolean);
    return `On /metrics, needing ${ways.join(" and ")}.`;
}

function MetricsAndLogs({ info }: { info: InstallInfo }) {
    const observability = info.observability;
    return (
        <SettingsSection
            icon={IconChartLine}
            anchor={OBSERVABILITY.metrics.anchor}
            docs={`${DOCS_URL}/observability/metrics`}
            title={OBSERVABILITY.metrics.title}
            description={
                <ConfigText text="Set in minibrain.yaml on the server, so they cannot be changed here." />
            }
        >
            <SettingsGroup>
                <Row
                    text={METRICS.prometheus}
                    description={
                        observability.metrics
                            ? scrapeAccess(observability)
                            : "Turn it on with metrics.addresses or metrics.token_file in minibrain.yaml, or MINIBRAIN_METRICS_TOKEN."
                    }
                >
                    <Text>{observability.metrics ? "On" : "Off"}</Text>
                </Row>
                <Row
                    text={METRICS.logFormat}
                    description="JSON writes one line per event to standard output. Set MINIBRAIN_LOG_FORMAT or logging.format in minibrain.yaml."
                >
                    <Text>{observability.log_format === "json" ? "JSON" : "Text"}</Text>
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

export function ObservabilitySettingsPage() {
    const { policies, byName } = usePolicyMap();
    const install = useInstallInfo();
    const info = install.data;
    return (
        <SettingsLayout
            title="Observability"
            caption="Traces, metrics and logs for your own monitoring, and the usage statistics sent to the minibrain developers."
        >
            <PoliciesError policies={policies} />
            <ErrorLine error={install.error} onRetry={install.refetch} />
            <SettingsSections>
                {policies.data && (
                    <PolicySection
                        icon={IconRadar}
                        section={OBSERVABILITY.otel}
                        description="Traces and metrics of /v1 requests, jobs and workers, sent only to your collector."
                        docs={`${DOCS_URL}/observability/opentelemetry`}
                        byName={byName}
                    />
                )}
                {info && <MetricsAndLogs info={info} />}
                {info && <UsageStatistics info={info} />}
            </SettingsSections>
        </SettingsLayout>
    );
}
