import { IconRouter, IconWorld, IconWorldUpload } from "@tabler/icons-react";
import { Badge, SettingsGroup, SettingsRow, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import { type InstallInfo, useInstallInfo } from "~/api/installQueries";
import { CopyButton } from "~/components/CopyButton";
import { Muted } from "~/components/Muted";
import { ErrorLine } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { When } from "~/components/When";
import { count } from "~/lib/format";
import { Text } from "~/pages/settings/InstallSettingsPage";
import {
    PoliciesError,
    PolicyChangesNote,
    PolicySection,
    usePolicyMap,
} from "~/pages/settings/PolicySections";
import { NETWORK } from "~/pages/settings/settingsIndex";

type Network = InstallInfo["network"];

const SHORT_FINGERPRINT = 23;
const ENGINE_CA = NETWORK.network.settings.engineCa;

function fingerprintText(value: string): string {
    return (value.match(/.{2}/g) ?? [value]).join(":").toUpperCase();
}

function EngineCaRow({ tls }: { tls: Network["engine_tls"] }) {
    if (!tls.authority) {
        return null;
    }
    const certificates = `${count(tls.certificates)} live engine ${tls.certificates === 1 ? "certificate" : "certificates"}`;
    const fingerprint = fingerprintText(tls.authority);
    return (
        <SettingsRow
            anchor={ENGINE_CA.anchor}
            label={ENGINE_CA.label}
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
                                {`${fingerprint.slice(0, SHORT_FINGERPRINT)}…`}
                            </span>
                        </TooltipTrigger>
                        <TooltipContent className="max-w-md break-all font-mono">
                            {fingerprint}
                        </TooltipContent>
                    </Tooltip>
                    <CopyButton value={fingerprint} label="Copy engine CA fingerprint" />
                </div>
            }
        />
    );
}

function Destinations({ network }: { network: Network }) {
    return (
        <SettingsSection
            icon={IconWorldUpload}
            anchor={NETWORK.destinations.anchor}
            title={NETWORK.destinations.title}
            description={NETWORK.destinations.settings.list.description}
        >
            {network.endpoints.length === 0 && (
                <Muted>No feature on this install reaches another host.</Muted>
            )}
            <SettingsGroup>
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

export function NetworkSettingsPage() {
    const { policies, byName } = usePolicyMap();
    const install = useInstallInfo();
    const network = install.data?.network;
    return (
        <SettingsLayout
            title="Network"
            caption="Which hosts this install may reach, and how gateways reach engines."
        >
            <PoliciesError policies={policies} />
            <ErrorLine error={install.error} onRetry={install.refetch} />
            <SettingsSections>
                {policies.data && (
                    <PolicySection
                        icon={IconWorld}
                        section={NETWORK.network}
                        description="Which outside hosts this install may reach."
                        byName={byName}
                    >
                        {network && <EngineCaRow tls={network.engine_tls} />}
                    </PolicySection>
                )}
                {policies.data && (
                    <PolicySection
                        icon={IconRouter}
                        section={NETWORK.gateways}
                        description="How long gateways answer without a coordinator, the longest a call runs, and how long a call waits for an On demand model to load."
                        byName={byName}
                    />
                )}
                {network && <Destinations network={network} />}
                <PolicyChangesNote />
            </SettingsSections>
        </SettingsLayout>
    );
}
