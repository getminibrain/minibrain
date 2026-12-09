import { IconUserPlus } from "@tabler/icons-react";
import { Button } from "obp-ui";
import { useState } from "react";
import { SettingsLayout } from "~/components/SettingsLayout";
import { ACCOUNTS } from "~/pages/settings/settingsIndex";
import { People } from "./AccountPeople";

export function AccountsSettingsPage() {
    const [inviting, setInviting] = useState(false);
    return (
        <SettingsLayout
            title="Accounts"
            caption="Everyone who can sign in, and their roles. Turning someone off signs them out at once and deletes the API keys they created."
            actions={
                <Button onClick={() => setInviting(true)}>
                    <IconUserPlus aria-hidden="true" />
                    {ACCOUNTS.people.settings.invite.label}
                </Button>
            }
        >
            <People inviting={inviting} onInvitingChange={setInviting} />
        </SettingsLayout>
    );
}
