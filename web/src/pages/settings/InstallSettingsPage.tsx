import {
    IconCpu,
    IconDownload,
    IconFolders,
    IconPackage,
    IconServer,
    IconUserShield,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
    Button,
    InfoTip,
    Link,
    SettingsGroup,
    SettingsRow,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { CopyButton } from "~/components/CopyButton";
import { QueryError } from "~/components/ErrorState";
import { Muted } from "~/components/Muted";
import { PoolLink } from "~/components/PoolLink";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SoftwareMark } from "~/components/SoftwareMark";
import { BrandMark } from "~/components/brand/BrandMark";
import { count } from "~/lib/format";
import { SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { bytes, relativeTime } from "~/lib/time";
import { NamesBadge, NamesLine } from "~/pages/settings/NamesModel";
import { DATA, INSTALL, type Setting } from "~/pages/settings/settingsIndex";

export type InstallInfo = components["schemas"]["InstallInfo"];

const DIAGNOSTICS = "/api/system/diagnostics";
export const INSTALL_KEY = ["system", "install"] as const;
const SHORT_COMMIT = 12;
const SHORT_PATH = 48;
const SOFTWARE = INSTALL.software.settings;
const LOCATIONS = INSTALL.locations.settings;
const COMPUTE = INSTALL.compute.settings;

export function useInstallInfo() {
    return useQuery({
        queryKey: INSTALL_KEY,
        queryFn: () => unwrap(api.GET("/api/system/install")),
    });
}

export function Text({ children, mono = false }: { children: ReactNode; mono?: boolean }) {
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

export function Row({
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
                            <Link
                                href={settingsHref(SETTINGS_PATHS.data, DATA.personalData.anchor)}
                                className="text-primary"
                            >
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

export function InstallSettingsPage() {
    const install = useInstallInfo();
    const info = install.data;
    return (
        <SettingsLayout
            title="This install"
            caption="Software versions, locations and compute as this install sees them."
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
                    <Compute info={info} />
                </SettingsSections>
            )}
        </SettingsLayout>
    );
}
