import { IconDots, IconPencil, IconTrash } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    DataGrid,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { usePerson } from "~/api/authQueries";
import {
    type KeyCreated,
    type KeyInfo,
    type ModelRef,
    type ModelRow,
    api,
    succeed,
} from "~/api/client";
import { When } from "~/components/When";
import { ROLE_LABELS, useCan } from "~/lib/access";
import { timeValue } from "~/lib/time";
import { Clipped } from "~/pages/models/detail/facts";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { ConnectDialog } from "./ConnectDialog";
import { KeyDialog, type KeyEditing, useRefreshKeys } from "./KeyDialog";
import { type Choice, ScopeCell, useChoiceIndex } from "./scope";

const KEY_STATUS: Record<
    KeyInfo["status"],
    { label: string; variant: "success" | "warning" | "destructive"; rank: number }
> = {
    active: { label: "Active", variant: "success", rank: 0 },
    no_access: { label: "No access", variant: "warning", rank: 1 },
    expired: { label: "Expired", variant: "destructive", rank: 2 },
};

function revokeConfirmation(key: KeyInfo, run: () => Promise<unknown>): Confirmation {
    const reach = key.all_models
        ? "every model"
        : key.models.map((model) => model.name).join(", ") || "any model";
    return {
        title: `Revoke ${key.name}?`,
        description: (
            <p>{`Apps using ${key.prefix}… stop reaching ${reach} within a second. This cannot be undone.`}</p>
        ),
        confirmLabel: "Revoke key",
        destructive: true,
        run,
    };
}

function KeyMenu({
    item,
    onEdit,
    onRevoke,
}: {
    item: KeyInfo;
    onEdit?: () => void;
    onRevoke: () => void;
}) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon-xs" aria-label={`Actions for key ${item.name}`}>
                    <IconDots />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48">
                {onEdit && (
                    <>
                        <DropdownMenuItem onSelect={onEdit}>
                            <IconPencil />
                            Edit scope
                        </DropdownMenuItem>
                        <DropdownMenuSeparator />
                    </>
                )}
                <DropdownMenuItem variant="destructive" onSelect={onRevoke}>
                    <IconTrash />
                    Revoke
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function columns(index: Map<string, Choice>, me: string | null): ColumnDef<KeyInfo, unknown>[] {
    return [
        {
            header: "Name",
            meta: {
                description:
                    "The name given to the key, usually after the app that uses it; it shows in the request log.",
            },
            id: "name",
            accessorFn: (key) => key.name.toLowerCase(),
            size: 220,
            cell: ({ row }) => (
                <Clipped text={row.original.name} className="block max-w-48 font-medium" />
            ),
        },
        {
            header: "Key ID",
            meta: {
                description:
                    "The start of the key, enough to tell which key an app holds; the full key is shown only once.",
            },
            id: "prefix",
            accessorFn: (key) => key.prefix,
            cell: ({ row }) => (
                <span className="font-mono text-sm whitespace-nowrap text-muted-foreground">
                    {`${row.original.prefix}…`}
                </span>
            ),
        },
        {
            header: "Scope",
            meta: {
                description:
                    "The models and upstream routes the key may call, or All models for every one, later ones included.",
            },
            id: "scope",
            enableSorting: false,
            size: 300,
            cell: ({ row }) => <ScopeCell item={row.original} index={index} />,
        },
        {
            header: "Agents",
            meta: {
                description:
                    "The role agents get when they use the key through the MCP server; None calls /v1 only.",
            },
            id: "role",
            accessorFn: (key) => key.role ?? "",
            size: 130,
            cell: ({ row }) => {
                const role = row.original.role;
                return role ? (
                    <span>{ROLE_LABELS[role]}</span>
                ) : (
                    <span className="text-muted-foreground">None</span>
                );
            },
        },
        {
            header: "Created by",
            meta: { description: "The account that created the key." },
            id: "created_by",
            accessorFn: (key) => key.created_by?.toLowerCase(),
            sortUndefined: "last",
            size: 180,
            cell: ({ row }) => {
                const by = row.original.created_by;
                if (!by) {
                    return <span className="text-muted-foreground">Unknown</span>;
                }
                return <span className="truncate">{by === me ? "You" : by}</span>;
            },
        },
        {
            header: "Created",
            meta: { description: "When the key was created." },
            id: "created",
            accessorFn: (key) => timeValue(key.created_at),
            size: 120,
            cell: ({ row }) => <When value={row.original.created_at} empty="" />,
        },
        {
            header: "Last used",
            meta: { description: "When the key last made a call." },
            id: "used",
            accessorFn: (key) => timeValue(key.last_used_at),
            sortUndefined: "last",
            size: 120,
            cell: ({ row }) => <When value={row.original.last_used_at} empty="Never" />,
        },
        {
            header: "Expires",
            meta: { description: "When the key stops working; Never when it has no expiry." },
            id: "expires",
            accessorFn: (key) => timeValue(key.expires_at) ?? Number.POSITIVE_INFINITY,
            size: 120,
            cell: ({ row }) => <When value={row.original.expires_at} empty="Never" />,
        },
        {
            header: "Status",
            meta: {
                description:
                    "Active, Expired, or No access when its scope holds no model or route.",
            },
            id: "status",
            accessorFn: (key) => KEY_STATUS[key.status].rank,
            size: 136,
            cell: ({ row }) => {
                const status = KEY_STATUS[row.original.status];
                return <Badge variant={status.variant}>{status.label}</Badge>;
            },
        },
    ];
}

export function KeysTable({
    rows,
    loading,
    empty,
    storageKey,
    onEdit,
    onRevoke,
}: {
    rows: KeyInfo[];
    loading: boolean;
    empty: ReactNode;
    storageKey: string;
    onEdit: (key: KeyInfo) => void;
    onRevoke: (key: KeyInfo) => void;
}) {
    const index = useChoiceIndex();
    const person = usePerson();
    const can = useCan();
    const me = person ? (person.email ?? person.name) : null;
    return (
        <DataGrid
            columns={columns(index, me)}
            rows={rows}
            getRowId={(key) => String(key.id)}
            loading={loading}
            loadingLabel="Loading API keys"
            storageKey={storageKey}
            empty={empty}
            minWidth="min-w-[900px]"
            rowActions={(key) => (
                <KeyMenu
                    item={key}
                    onEdit={key.all_models && !can.admin ? undefined : () => onEdit(key)}
                    onRevoke={() => onRevoke(key)}
                />
            )}
        />
    );
}

export function useKeyManager(row: ModelRow | null = null) {
    const refresh = useRefreshKeys();
    const [editing, setEditing] = useState<KeyEditing | null>(null);
    const [created, setCreated] = useState<KeyCreated | null>(null);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const revoke = (key: KeyInfo) =>
        setConfirmation(
            revokeConfirmation(key, async () => {
                await succeed(
                    api.DELETE("/api/keys/{key_id}", { params: { path: { key_id: key.id } } }),
                );
                await refresh();
            }),
        );
    const dialogs = (
        <>
            <ConnectDialog
                open={created !== null}
                onOpenChange={(open) => !open && setCreated(null)}
                row={row}
                created={created}
            />
            <KeyDialog
                editing={editing}
                onOpenChange={(open) => !open && setEditing(null)}
                onCreated={setCreated}
            />
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </>
    );
    return {
        create: (models: ModelRef[] = []) => setEditing({ mode: "create", models }),
        edit: (key: KeyInfo) => setEditing({ mode: "edit", key }),
        revoke,
        dialogs,
    };
}
