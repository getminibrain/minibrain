import {
    IconBook2,
    IconChartBar,
    IconCpu,
    IconDownload,
    IconEye,
    IconFolders,
    IconPackage,
    IconRadar,
    IconServer,
    IconShieldCheck,
    IconUserShield,
    IconWorld,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    CodeBlock,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    InfoTip,
    Link,
    SettingsGroup,
    SettingsRow,
    Switch,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { CopyButton } from "~/components/CopyButton";
import { QueryError } from "~/components/ErrorState";
import { Muted } from "~/components/Muted";
import { PoolLink } from "~/components/PoolLink";
import { errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SoftwareMark } from "~/components/SoftwareMark";
import { SourceBadge } from "~/components/SourceBadge";
import { When } from "~/components/When";
import { BrandMark } from "~/components/brand/BrandMark";
import { count } from "~/lib/format";
import { bytes, relativeTime } from "~/lib/time";
import { NamesBadge, NamesLine } from "~/pages/settings/NamesModel";
import { INSTALL, type Setting } from "~/pages/settings/settingsIndex";

type InstallInfo = components["schemas"]["InstallInfo"];
type Network = components["schemas"]["InstallNetwork"];
type Usage = components["schemas"]["InstallUsage"];

const DIAGNOSTICS = "/api/system/diagnostics";
const INSTALL_KEY = ["system", "install"] as const;
const USAGE_POLICY = "usage_statistics";
const SHORT_COMMIT = 12;
const SHORT_PATH = 48;

const NETWORK_MODES: Record<Network["mode"], [string, string]> = {
    offline: ["Off", "minibrain makes no outbound calls."],
    allowlist: ["Allowlist", "Only the allowed hosts are reached."],
    open: ["Open", "Any host the features below need can be reached."],
};

const SOFTWARE = INSTALL.software.settings;
const LOCATIONS = INSTALL.locations.settings;
const CATALOGUE = INSTALL.catalogue.settings;
const COMPUTE = INSTALL.compute.settings;
const NETWORK = INSTALL.network.settings;
const OBSERVABILITY = INSTALL.observability.settings;
const USAGE = INSTALL.usage.settings;

const LOCK_SOURCES: Record<string, string> = {
    environment: "Set by environment",
    "config file": "Set by config file",
};

function Text({ children, mono = false }: { children: ReactNode; mono?: boolean }) {
    return <span className={cn("tabular-nums", mono && "font-mono")}>{children}</span>;
}

function shortPath(value: string): string {
    return value.length > SHORT_PATH ? `…${value.slice(-(SHORT_PATH - 1))}` : value;
}

function Path({ value, label }: { value: string; label: string }) {
    return (
        <div className="flex min-w-0 items-center gap-1">
            <Tooltip>
                <TooltipTrigger asChild>
                    <span className="max-w-[min(28rem,60vw)] truncate font-mono">
                        {shortPath(value)}
                    </span>
                </TooltipTrigger>
                <TooltipContent className="max-w-md break-all">{value}</TooltipContent>
            </Tooltip>
            <CopyButton value={value} label={`Copy ${label.toLowerCase()}`} />
        </div>
    );
}

function described(description: ReactNode): ReactNode {
    return typeof description === "string" ? <ConfigText text={description} /> : description;
}

function Row({
    text,
    description,
    children,
}: {
    text: Setting;
    description?: ReactNode;
    children: ReactNode;
}) {
    return (
        <SettingsRow
            anchor={text.anchor}
            label={text.label}
            description={described(description)}
            control={children}
        />
    );
}

function SoftwareRow({
    text,
    mark,
    fallback,
    description,
    children,
}: {
    text: Setting;
    mark: string;
    fallback?: ReactNode;
    description?: ReactNode;
    children: ReactNode;
}) {
    return (
        <SettingsRow
            anchor={text.anchor}
            label={
                <span className="flex items-center gap-2.5">
                    <SoftwareMark name={mark} fallback={fallback} />
                    {text.label}
                </span>
            }
            description={described(description)}
            control={children}
        />
    );
}

function version(value: string | null | undefined): ReactNode {
    return value ? <Text>{value}</Text> : <Muted>Not installed</Muted>;
}

function Software({ info }: { info: InstallInfo }) {
    const software = info.software;
    return (
        <SettingsSection
            icon={IconPackage}
            anchor={INSTALL.software.anchor}
            title={INSTALL.software.title}
            description="Versions of minibrain and the libraries it runs on."
        >
            <SettingsGroup>
                <SoftwareRow
                    text={SOFTWARE.minibrain}
                    mark="minibrain"
                    fallback={<BrandMark size={16} />}
                >
                    <Text>{software.minibrain}</Text>
                </SoftwareRow>
                <SoftwareRow
                    text={SOFTWARE.build}
                    mark="git"
                    description={
                        software.commit ? "The commit this install was built from." : undefined
                    }
                >
                    {software.commit ? (
                        <div className="flex items-center gap-1">
                            <Text mono>{software.commit.slice(0, SHORT_COMMIT)}</Text>
                            <CopyButton value={software.commit} label="Copy commit" />
                        </div>
                    ) : (
                        <Muted>Not recorded</Muted>
                    )}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.python} mark="python">
                    {version(software.python)}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.duckdb} mark="duckdb">
                    {version(software.duckdb)}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.pytorch} mark="pytorch">
                    {version(software.torch)}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.transformers} mark="transformers">
                    {version(software.transformers)}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.presidio} mark="presidio">
                    {version(software.presidio)}
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.spacy} mark="spacy">
                    {version(software.spacy)}
                </SoftwareRow>
                <SoftwareRow
                    text={SOFTWARE.namesModel}
                    mark="names model"
                    fallback={<IconUserShield className="text-muted-foreground" />}
                    description={
                        <>
                            <NamesLine names={info.names} />{" "}
                            <Link href="/settings/data#personal-data" className="text-primary">
                                Open Data settings
                            </Link>
                        </>
                    }
                >
                    <NamesBadge names={info.names} />
                </SoftwareRow>
                <SoftwareRow text={SOFTWARE.os} mark={software.system}>
                    <Text>{software.system}</Text>
                </SoftwareRow>
                <SoftwareRow
                    text={SOFTWARE.arch}
                    mark="cpu"
                    fallback={<IconCpu className="text-muted-foreground" />}
                >
                    <Text>{software.arch}</Text>
                </SoftwareRow>
            </SettingsGroup>
        </SettingsSection>
    );
}

function webDescription(places: InstallInfo["places"]): string {
    if (places.web_url) {
        return `Served from ${places.web_url} while developing.`;
    }
    if (!places.web_built_at) {
        return "No build found in this folder.";
    }
    const bundle = places.web_bundle ? `, ${places.web_bundle}` : "";
    return `Built ${relativeTime(places.web_built_at)}${bundle}`;
}

function Locations({ info }: { info: InstallInfo }) {
    const places = info.places;
    const sqlite = places.database_kind === "sqlite";
    const s3 = places.storage_kind === "s3";
    return (
        <SettingsSection
            icon={IconFolders}
            anchor={INSTALL.locations.anchor}
            title={INSTALL.locations.title}
            description="Where this install keeps its settings, database and files."
        >
            <SettingsGroup>
                <Row text={LOCATIONS.server}>
                    <PoolLink name="local" machine={places.host} align="end" />
                </Row>
                <Row
                    text={LOCATIONS.home}
                    description="Settings, secrets, the database and model files."
                >
                    <Path value={places.home} label="Home folder" />
                </Row>
                <Row
                    text={LOCATIONS.database}
                    description={
                        sqlite
                            ? `SQLite, ${bytes(places.database_bytes)}`
                            : "PostgreSQL. The address is shown without its password."
                    }
                >
                    <Path value={places.database_location} label="Database location" />
                </Row>
                <Row
                    text={LOCATIONS.artifactStorage}
                    description={
                        s3
                            ? "S3-compatible bucket"
                            : "Folder on the coordinator's disk, in pool local"
                    }
                >
                    <Path
                        value={s3 ? (places.storage_bucket ?? "") : places.storage_location}
                        label={s3 ? "Bucket" : "Artifact folder"}
                    />
                </Row>
                {s3 && places.storage_endpoint && (
                    <Row text={LOCATIONS.storageEndpoint}>
                        <Path value={places.storage_endpoint} label="Storage endpoint" />
                    </Row>
                )}
                <Row text={LOCATIONS.web} description={webDescription(places)}>
                    <Path value={places.web_path} label="Web UI folder" />
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

function snapshotText(snapshot: string): string {
    return `${snapshot.replace("T", " ")} UTC`;
}

function Catalogue({ info }: { info: InstallInfo }) {
    const catalogue = info.catalogue;
    const current = catalogue.snapshot ?? catalogue.bundled_snapshot;
    return (
        <SettingsSection
            icon={IconBook2}
            anchor={INSTALL.catalogue.anchor}
            title={INSTALL.catalogue.title}
            description="The model information Discover shows, and when it was last checked."
        >
            <SettingsGroup>
                <Row
                    text={CATALOGUE.version}
                    description={
                        current === catalogue.bundled_snapshot
                            ? "The catalogue bundled with this release."
                            : `Updated since the bundled ${snapshotText(catalogue.bundled_snapshot)}.`
                    }
                >
                    <Text>{snapshotText(current)}</Text>
                </Row>
                <Row
                    text={CATALOGUE.entries}
                    description={`Model information from ${catalogue.source}.`}
                >
                    <Text>{count(catalogue.entries)}</Text>
                </Row>
                <Row text={CATALOGUE.checked}>
                    {catalogue.synced_at ? (
                        <When value={catalogue.synced_at} />
                    ) : (
                        <Muted>Never</Muted>
                    )}
                </Row>
                <Row
                    text={CATALOGUE.verified}
                    description={`Last hash check across ${count(catalogue.models)} models on this install.`}
                >
                    {catalogue.models_verified_at ? (
                        <When value={catalogue.models_verified_at} />
                    ) : (
                        <Muted>Never</Muted>
                    )}
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

function Compute({ info }: { info: InstallInfo }) {
    const compute = info.compute;
    return (
        <SettingsSection
            icon={IconServer}
            anchor={INSTALL.compute.anchor}
            title={INSTALL.compute.title}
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
                <Row text={COMPUTE.pools}>
                    <Text>{count(compute.pools)}</Text>
                </Row>
                <Row text={COMPUTE.machines}>
                    <Text>{`${count(compute.machines_online)} of ${count(compute.machines)} online`}</Text>
                </Row>
                <Row
                    text={COMPUTE.workers}
                    description="Processes that run training and evaluation jobs."
                >
                    <Text>{count(compute.workers_online)}</Text>
                </Row>
                <Row
                    text={COMPUTE.engines}
                    description="Model servers reporting in the last 30 seconds."
                >
                    <Text>{count(compute.engines_online)}</Text>
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

const SHORT_FINGERPRINT = 23;

function fingerprintText(value: string): string {
    return (value.match(/.{2}/g) ?? [value]).join(":").toUpperCase();
}

function EngineTlsRows({ tls }: { tls: Network["engine_tls"] }) {
    const lock = LOCK_SOURCES[tls.source];
    const certificates = `${count(tls.certificates)} live engine ${tls.certificates === 1 ? "certificate" : "certificates"}`;
    return (
        <>
            <Row
                text={NETWORK.engineTls}
                description={
                    tls.on
                        ? "Gateways reach engines on other machines over TLS 1.2 or later and check each engine's certificate. Engines on localhost use plain HTTP."
                        : "Off: gateways reach engines on other machines over plain HTTP. Keep it off only where the network encrypts traffic itself."
                }
            >
                <div className="flex items-center gap-2">
                    {tls.locked && lock && <Badge variant="neutral">{lock}</Badge>}
                    {tls.on ? <Text>On</Text> : <Badge variant="warning">Off</Badge>}
                </div>
            </Row>
            {tls.authority && (
                <SettingsRow
                    label="Engine CA"
                    description={
                        <>
                            {`SHA-256 fingerprint. ${certificates}. Expires `}
                            <When value={tls.authority_expires_at} />
                            {"."}
                        </>
                    }
                    control={
                        <div className="flex min-w-0 items-center gap-1">
                            <Tooltip>
                                <TooltipTrigger asChild>
                                    <span className="font-mono">
                                        {`${fingerprintText(tls.authority).slice(0, SHORT_FINGERPRINT)}…`}
                                    </span>
                                </TooltipTrigger>
                                <TooltipContent className="max-w-md break-all font-mono">
                                    {fingerprintText(tls.authority)}
                                </TooltipContent>
                            </Tooltip>
                            <CopyButton
                                value={fingerprintText(tls.authority)}
                                label="Copy engine CA fingerprint"
                            />
                        </div>
                    }
                />
            )}
        </>
    );
}

function NetworkSection({ info }: { info: InstallInfo }) {
    const network = info.network;
    const [mode, explanation] = NETWORK_MODES[network.mode];
    const lock = LOCK_SOURCES[network.source];
    return (
        <SettingsSection
            icon={IconWorld}
            anchor={INSTALL.network.anchor}
            title={INSTALL.network.title}
            description="Where this install may connect."
            actions={
                <Button variant="outline" asChild>
                    <Link href="/settings/security">
                        <IconShieldCheck />
                        Change in Security
                    </Link>
                </Button>
            }
        >
            <SettingsGroup>
                <Row text={NETWORK.outbound} description={explanation}>
                    <div className="flex items-center gap-2">
                        {network.locked && lock && <Badge variant="neutral">{lock}</Badge>}
                        <Text>{mode}</Text>
                    </div>
                </Row>
                {network.mode === "allowlist" && (
                    <Row text={NETWORK.allowedHosts}>
                        {network.allowed_hosts.length > 0 ? (
                            <Text mono>{network.allowed_hosts.join(", ")}</Text>
                        ) : (
                            <Muted>None</Muted>
                        )}
                    </Row>
                )}
                <EngineTlsRows tls={network.engine_tls} />
                {network.endpoints.map((endpoint) => (
                    <SettingsRow
                        key={endpoint.name}
                        label={endpoint.name}
                        description={
                            <>
                                <span className="font-mono break-all">{endpoint.url}</span>
                                {!endpoint.by_policy && (
                                    <span>
                                        {" "}
                                        You configured this; the network policy does not apply.
                                    </span>
                                )}
                                {endpoint.inside_network && (
                                    <span> An admin marked it inside your network.</span>
                                )}
                            </>
                        }
                        control={
                            endpoint.by_policy ? (
                                <Badge variant={endpoint.allowed ? "info" : "neutral"}>
                                    {endpoint.allowed ? "Allowed" : "Blocked"}
                                </Badge>
                            ) : (
                                <Text>Always used</Text>
                            )
                        }
                    />
                ))}
            </SettingsGroup>
        </SettingsSection>
    );
}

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
            anchor={INSTALL.usage.anchor}
            title={INSTALL.usage.title}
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

function Observability({ info }: { info: InstallInfo }) {
    const observability = info.observability;
    return (
        <SettingsSection
            icon={IconRadar}
            anchor={INSTALL.observability.anchor}
            title={INSTALL.observability.title}
            description="Metrics, traces and logs for your own monitoring."
            actions={
                <Button variant="outline" asChild>
                    <Link href="/settings/security">
                        <IconShieldCheck />
                        OpenTelemetry in Security
                    </Link>
                </Button>
            }
        >
            <SettingsGroup>
                <Row
                    text={OBSERVABILITY.otel}
                    description="Traces and metrics of /v1 requests, jobs and workers, sent only to your collector."
                >
                    <Text>{observability.otlp ? "On" : "Off"}</Text>
                </Row>
                <Row
                    text={OBSERVABILITY.prometheus}
                    description={
                        observability.metrics
                            ? scrapeAccess(observability)
                            : "Turn it on with metrics.addresses or metrics.token_file in minibrain.yaml, or MINIBRAIN_METRICS_TOKEN."
                    }
                >
                    <Text>{observability.metrics ? "On" : "Off"}</Text>
                </Row>
                <Row
                    text={OBSERVABILITY.logFormat}
                    description="JSON writes one line per event to standard output. Set MINIBRAIN_LOG_FORMAT or logging.format in minibrain.yaml."
                >
                    <Text>{observability.log_format === "json" ? "JSON" : "Text"}</Text>
                </Row>
            </SettingsGroup>
        </SettingsSection>
    );
}

export function InstallSettingsPage() {
    const install = useQuery({
        queryKey: INSTALL_KEY,
        queryFn: () => unwrap(api.GET("/api/system/install")),
    });
    const info = install.data;
    return (
        <SettingsLayout
            title="This install"
            caption="Software versions, locations, compute and network as this install sees them."
            actions={
                <>
                    <InfoTip label="What the diagnostics file holds">
                        Versions, settings, policies, job counts and recent server warnings, as a
                        zip for a support request. Secrets, tokens and passwords are left out.
                    </InfoTip>
                    <Button variant="outline" asChild>
                        <a href={DIAGNOSTICS} download>
                            <IconDownload />
                            {INSTALL.diagnostics.settings.download.label}
                        </a>
                    </Button>
                </>
            }
        >
            {!info && <QueryError heading="h2" error={install.error} retry={install.refetch} />}
            {info && (
                <SettingsSections>
                    <Software info={info} />
                    <Locations info={info} />
                    <Catalogue info={info} />
                    <Compute info={info} />
                    <NetworkSection info={info} />
                    <UsageStatistics info={info} />
                    <Observability info={info} />
                </SettingsSections>
            )}
        </SettingsLayout>
    );
}
