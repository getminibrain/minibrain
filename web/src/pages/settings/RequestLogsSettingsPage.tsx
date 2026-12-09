import { IconFileText } from "@tabler/icons-react";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSections } from "~/components/SettingsSection";
import { DOCS_URL } from "~/components/navigation";
import {
    PoliciesError,
    PolicyChangesNote,
    PolicySection,
    usePolicyMap,
} from "~/pages/settings/PolicySections";
import { REQUEST_LOGS } from "~/pages/settings/settingsIndex";

export function RequestLogsSettingsPage() {
    const { policies, byName } = usePolicyMap();
    return (
        <SettingsLayout
            title="Request logs"
            caption="Whether request logs keep inputs and answers, and how long they are kept."
        >
            <PoliciesError policies={policies} />
            <SettingsSections>
                {policies.data && (
                    <PolicySection
                        icon={IconFileText}
                        section={REQUEST_LOGS.requestLogs}
                        description="Every /v1 call's time, model, version, key, status, latency, tokens and response ID are always logged; they hold no content."
                        docs={`${DOCS_URL}/security/policies#request-logs`}
                        byName={byName}
                    />
                )}
                <PolicyChangesNote />
            </SettingsSections>
        </SettingsLayout>
    );
}
