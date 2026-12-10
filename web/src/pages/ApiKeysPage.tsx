import { IconKey, IconRobot } from "@tabler/icons-react";
import { Button, CheckboxSelect, ClearFilters, FilterCount, NoMatches, SearchInput } from "obp-ui";
import { useState } from "react";
import type { KeyInfo } from "~/api/client";
import { useKeys } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { PageHeader } from "~/components/PageHeader";
import { Page } from "~/components/Section";
import { ConnectDialog } from "~/components/keys/ConnectDialog";
import { KeysTable, useKeyManager } from "~/components/keys/KeysTable";
import { useCan } from "~/lib/access";
import { splitList, useListSearch } from "~/lib/listSearch";
import { API_KEYS_PATH } from "~/lib/modelLinks";

const KEYS = ["scope", "q"] as const;

type ScopeKind = "all" | "models" | "none";

const SCOPES: { value: ScopeKind; label: string }[] = [
    { value: "all", label: "All models" },
    { value: "models", label: "Selected models" },
    { value: "none", label: "No access" },
];

function scopeOf(key: KeyInfo): ScopeKind {
    if (key.all_models) {
        return "all";
    }
    return key.models.length > 0 ? "models" : "none";
}

function matches(key: KeyInfo, query: string): boolean {
    const wanted = query.trim().toLowerCase();
    if (!wanted) {
        return true;
    }
    const haystack = [
        key.name,
        key.prefix,
        key.created_by ?? "",
        ...key.models.flatMap((model) => [model.name, model.key]),
    ];
    return haystack.some((value) => value.toLowerCase().includes(wanted));
}

type Manager = ReturnType<typeof useKeyManager>;

function KeyList({ manager }: { manager: Manager }) {
    const list = useKeys();
    const { search, update } = useListSearch(API_KEYS_PATH, KEYS);
    const scopes = splitList(search.scope);
    const all = list.data ?? [];
    const rows = all.filter(
        (key) =>
            (scopes.length === 0 || scopes.includes(scopeOf(key))) && matches(key, search.q ?? ""),
    );
    const filtering = scopes.length > 0 || Boolean(search.q);
    const clear = () => update({ scope: "", q: "" });
    const options = SCOPES.map((scope) => ({
        ...scope,
        count: all.filter((key) => scopeOf(key) === scope.value).length,
    }));
    return (
        <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2">
                <SearchInput
                    aria-label="Search keys"
                    placeholder="Search by name, key, model or person"
                    value={search.q ?? ""}
                    onValueChange={(q) => update({ q })}
                    className="w-full min-w-48 max-w-xs flex-1"
                />
                <CheckboxSelect
                    label="Scope"
                    allLabel="Any scope"
                    noun="scopes"
                    options={options}
                    value={scopes}
                    onValueChange={(next) => update({ scope: next.join(",") })}
                />
                <ClearFilters shown={filtering} onClear={clear} />
                <FilterCount
                    shown={list.data ? rows.length : undefined}
                    total={list.data ? all.length : undefined}
                    noun="key"
                />
            </div>
            <KeysTable
                rows={rows}
                loading={list.isLoading}
                storageKey="minibrain.keys.all"
                onEdit={manager.edit}
                onRevoke={manager.revoke}
                empty={
                    list.error ? (
                        <SectionError error={list.error} retry={list.refetch} />
                    ) : filtering ? (
                        <NoMatches onClear={clear}>No keys match these filters.</NoMatches>
                    ) : (
                        <div className="flex flex-wrap items-center gap-2">
                            <p className="text-muted-foreground">No keys yet.</p>
                            <Button variant="outline" onClick={() => manager.create()}>
                                <IconKey aria-hidden="true" />
                                Create key
                            </Button>
                        </div>
                    )
                }
            />
        </div>
    );
}

export function ApiKeysPage() {
    const can = useCan();
    const manager = useKeyManager();
    const [connecting, setConnecting] = useState(false);
    return (
        <Page wide>
            <PageHeader
                title="API keys"
                caption={
                    can.admin
                        ? "Every key on this install. Apps call /v1 with them; each reaches only the models in its scope."
                        : "Your keys. Apps call /v1 with them; each reaches only the models in its scope."
                }
                actions={
                    <>
                        {can.build && (
                            <Button variant="outline" onClick={() => setConnecting(true)}>
                                <IconRobot aria-hidden="true" />
                                Connect an agent
                            </Button>
                        )}
                        <Button onClick={() => manager.create()}>
                            <IconKey aria-hidden="true" />
                            Create key
                        </Button>
                    </>
                }
            />
            <KeyList manager={manager} />
            {manager.dialogs}
            <ConnectDialog open={connecting} onOpenChange={setConnecting} agentOnly />
        </Page>
    );
}
