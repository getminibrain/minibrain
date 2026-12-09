import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSections } from "~/components/SettingsSection";
import { People } from "./AccountPeople";

export function AccountsSettingsPage() {
    return (
        <SettingsLayout title="Accounts" caption="People who can sign in, and their roles.">
            <SettingsSections>
                <People />
            </SettingsSections>
        </SettingsLayout>
    );
}
