import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { NumberSettingRow } from "~/components/NumberSettingRow";
import { PolicyLabel } from "~/components/PolicyLabel";
import { policyAnchor } from "~/pages/settings/settingsIndex";

export type PolicyInfo = components["schemas"]["PolicyInfo"];

export const POLICIES_KEY = ["policies"] as const;
const WHOLE: Intl.NumberFormatOptions = { maximumFractionDigits: 0 };

export function usePolicies() {
    return useQuery({ queryKey: POLICIES_KEY, queryFn: () => unwrap(api.GET("/api/policies")) });
}

export function usePolicyChange(name: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (value: unknown) =>
            unwrap(
                api.PUT("/api/policies/{name}", { params: { path: { name } }, body: { value } }),
            ),
        onSuccess: async (policies) => {
            client.setQueryData(POLICIES_KEY, policies);
            await client.invalidateQueries({ queryKey: ["audit"] });
        },
    });
}

export function policyId(policy: PolicyInfo): string {
    return `policy-${policy.name.replaceAll("_", "-")}`;
}

export function PolicyNumberRow({
    policy,
    unit,
    format = WHOLE,
}: {
    policy: PolicyInfo;
    unit?: string;
    format?: Intl.NumberFormatOptions;
}) {
    const change = usePolicyChange(policy.name);
    return (
        <NumberSettingRow
            id={policyId(policy)}
            anchor={policyAnchor(policy.name)}
            label={<PolicyLabel policy={policy} />}
            description={policy.description}
            value={typeof policy.value === "number" ? policy.value : undefined}
            min={policy.minimum ?? 0}
            max={policy.maximum ?? undefined}
            format={format}
            unit={unit}
            locked={policy.locked ? policy.source : null}
            pending={change.isPending}
            error={change.error}
            onSave={(next, saved) => change.mutate(next, { onSuccess: saved })}
        />
    );
}
