import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SettingsRow, Switch } from "obp-ui";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ConfigText } from "~/components/ConfigText";
import { NumberSettingRow } from "~/components/NumberSettingRow";
import { PolicyLabel } from "~/components/PolicyLabel";
import { errorMessage } from "~/components/Section";
import { policyAnchor } from "~/pages/settings/settingsIndex";

type PolicyInfo = components["schemas"]["PolicyInfo"];

const POLICIES_KEY = ["policies"] as const;
const WHOLE: Intl.NumberFormatOptions = { maximumFractionDigits: 0 };

export function usePolicies() {
    return useQuery({ queryKey: POLICIES_KEY, queryFn: () => unwrap(api.GET("/api/policies")) });
}

export async function policyChanged(client: QueryClient, policies: unknown): Promise<void> {
    client.setQueryData(POLICIES_KEY, policies);
    await client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== POLICIES_KEY[0] });
}

function usePolicyChange(name: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (value: unknown) =>
            unwrap(
                api.PUT("/api/policies/{name}", { params: { path: { name } }, body: { value } }),
            ),
        onSuccess: (policies) => policyChanged(client, policies),
    });
}

export function policyId(policy: PolicyInfo): string {
    return `policy-${policy.name.replaceAll("_", "-")}`;
}

export function PolicyNumberRow({
    policy,
    format = WHOLE,
    inactive,
}: {
    policy: PolicyInfo;
    format?: Intl.NumberFormatOptions;
    inactive?: string;
}) {
    const change = usePolicyChange(policy.name);
    return (
        <NumberSettingRow
            id={policyId(policy)}
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={<ConfigText text={inactive ?? policy.description} />}
            inactive={Boolean(inactive)}
            value={typeof policy.value === "number" ? policy.value : undefined}
            min={policy.minimum ?? 0}
            max={policy.maximum ?? undefined}
            format={format}
            unit={policy.unit || undefined}
            locked={policy.locked ? policy.source : null}
            pending={change.isPending}
            error={change.error}
            onSave={(next, saved) => change.mutate(next, { onSuccess: saved })}
        />
    );
}

export function PolicySwitchRow({ policy }: { policy: PolicyInfo }) {
    const change = usePolicyChange(policy.name);
    const id = policyId(policy);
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
                    readOnly={change.isPending || policy.locked}
                    onCheckedChange={(checked) => change.mutate(checked)}
                />
            }
        />
    );
}
