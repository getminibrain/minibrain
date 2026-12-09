import { IconClock, IconKey, IconLogin } from "@tabler/icons-react";
import {
    Badge,
    SettingsGroup,
    SettingsRow,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "obp-ui";
import { useAccounts, useSession } from "~/api/authQueries";
import { ConfigText } from "~/components/ConfigText";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { DOCS_URL } from "~/components/navigation";
import { ROLE_LABELS } from "~/lib/access";
import {
    PoliciesError,
    PolicyChangesNote,
    PolicySection,
    usePolicyMap,
} from "~/pages/settings/PolicySections";
import { SIGN_IN } from "~/pages/settings/settingsIndex";

const SOURCES = SIGN_IN.sources.settings;

function ssoDescription(issuer: string, claim: string | null, trustEmail: boolean): string {
    const flow = `OpenID Connect with ${issuer}, authorization code with PKCE.`;
    const groups = `Groups come from the ${claim ?? "groups"} claim.`;
    const emails = trustEmail
        ? "Emails are taken without email_verified (auth.oidc.trust_email)."
        : "Emails are taken only when marked verified.";
    return `${flow} ${groups} ${emails}`;
}

function SignInSources() {
    const session = useSession();
    const list = useAccounts(true);
    const methods = session.data?.methods;
    const info = list.data;
    return (
        <SettingsSection
            icon={IconLogin}
            anchor={SIGN_IN.sources.anchor}
            title={SIGN_IN.sources.title}
            description={
                <ConfigText text="Set in minibrain.yaml on the server, so they cannot be changed here." />
            }
        >
            <SettingsGroup>
                <SettingsRow
                    anchor={SOURCES.passwords.anchor}
                    label={SOURCES.passwords.label}
                    description={
                        methods?.local === false ? (
                            <>
                                {
                                    "No account has a password, so the sign-in page shows only single sign-on. Invite someone under Accounts, or run "
                                }
                                <span className="font-mono">minibrain admin create</span>
                                {" on the server, to bring the form back."}
                            </>
                        ) : (
                            SOURCES.passwords.description
                        )
                    }
                    control={
                        <Badge variant={methods?.local === false ? "neutral" : "success"}>
                            {methods?.local === false ? "Hidden" : "On"}
                        </Badge>
                    }
                />
                <SettingsRow
                    anchor={SOURCES.sso.anchor}
                    label={SOURCES.sso.label}
                    description={
                        <ConfigText
                            text={
                                info?.oidc_issuer
                                    ? ssoDescription(
                                          info.oidc_issuer,
                                          info.oidc_groups_claim,
                                          info.oidc_trust_email,
                                      )
                                    : "Add auth.oidc with an issuer and client_id to sign people in with Entra, Okta, ADFS or Keycloak."
                            }
                        />
                    }
                    control={
                        <Badge variant={methods?.oidc ? "success" : "neutral"}>
                            {methods?.oidc ? "On" : "Off"}
                        </Badge>
                    }
                />
                <SettingsRow
                    anchor={SOURCES.proxy.anchor}
                    label={SOURCES.proxy.label}
                    description={
                        info?.proxy_addresses.length ? (
                            `Trusts user, email and groups headers from ${info.proxy_addresses.join(", ")} only.`
                        ) : (
                            <ConfigText text="Add auth.proxy.addresses to sign people in from your proxy's headers." />
                        )
                    }
                    control={
                        <Badge variant={methods?.proxy ? "success" : "neutral"}>
                            {methods?.proxy ? "On" : "Off"}
                        </Badge>
                    }
                />
            </SettingsGroup>
            {info && info.mapping.length > 0 ? (
                <div className="mt-4 overflow-x-auto rounded-md border">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Group</TableHead>
                                <TableHead>Role</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {info.mapping.map((item) => (
                                <TableRow key={item.group}>
                                    <TableCell className="font-mono">{item.group}</TableCell>
                                    <TableCell>{ROLE_LABELS[item.role]}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            ) : (
                <p className="mt-4 text-muted-foreground">
                    <ConfigText text="No groups are mapped. auth.roles in minibrain.yaml maps identity provider groups to roles." />
                </p>
            )}
        </SettingsSection>
    );
}

export function SignInSettingsPage() {
    const { policies, byName } = usePolicyMap();
    return (
        <SettingsLayout
            title="Sign-in"
            caption="How people sign in, the role they start with, how long sessions last and when API keys expire."
        >
            <PoliciesError policies={policies} />
            <SettingsSections>
                <SignInSources />
                {policies.data && (
                    <PolicySection
                        icon={IconClock}
                        section={SIGN_IN.rolesAndSessions}
                        description="Applies when accounts are on."
                        docs={`${DOCS_URL}/security/accounts#sessions`}
                        byName={byName}
                    />
                )}
                {policies.data && (
                    <PolicySection
                        icon={IconKey}
                        section={SIGN_IN.apiKeys}
                        description="Applies to keys made from now on."
                        docs={`${DOCS_URL}/security/policies#api-key-expiry`}
                        byName={byName}
                    />
                )}
                <PolicyChangesNote />
            </SettingsSections>
        </SettingsLayout>
    );
}
