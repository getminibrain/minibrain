import { IconKey, IconPlug } from "@tabler/icons-react";
import { Button } from "obp-ui";
import { type ReactNode, useState } from "react";
import type { KeyCreated, ModelRef, ModelRow } from "~/api/client";
import { useKeys } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { PanelSection, PanelSections } from "~/components/Section";
import { KeysTable, useKeyManager } from "~/components/keys/KeysTable";
import { keyCovers } from "~/components/keys/scope";
import { useCan } from "~/lib/access";
import { ConnectDialog } from "./connect";

function ModelKeys({
    scope,
    onCreated,
    secretActions,
}: {
    scope: ModelRef;
    onCreated: (key: KeyCreated) => void;
    secretActions: ReactNode;
}) {
    const list = useKeys();
    const manager = useKeyManager(onCreated, secretActions);
    const rows = (list.data ?? []).filter((key) => keyCovers(key, scope));
    return (
        <PanelSection
            icon={IconKey}
            title="API keys"
            actions={
                <Button onClick={() => manager.create([scope])}>
                    <IconKey aria-hidden="true" />
                    Create key
                </Button>
            }
            bare
        >
            <div className="flex flex-col gap-3">
                <KeysTable
                    rows={rows}
                    loading={list.isLoading}
                    storageKey="minibrain.keys.model"
                    empty={
                        list.error ? (
                            <SectionError error={list.error} retry={list.refetch} />
                        ) : (
                            "No keys can call this model yet."
                        )
                    }
                    onEdit={manager.edit}
                    onRevoke={manager.revoke}
                />
            </div>
            {manager.dialogs}
        </PanelSection>
    );
}

export function KeysTab({ row }: { row: ModelRow }) {
    const can = useCan();
    const [created, setCreated] = useState<KeyCreated | null>(null);
    const [connecting, setConnecting] = useState(false);
    return (
        <PanelSections>
            {can.build && (
                <ModelKeys
                    scope={{ kind: row.kind, key: row.key }}
                    onCreated={setCreated}
                    secretActions={
                        <Button variant="outline" onClick={() => setConnecting(true)}>
                            <IconPlug aria-hidden="true" />
                            Connect
                        </Button>
                    }
                />
            )}
            <ConnectDialog
                row={row}
                open={connecting}
                onOpenChange={setConnecting}
                keyValue={created?.secret ?? null}
            />
        </PanelSections>
    );
}
