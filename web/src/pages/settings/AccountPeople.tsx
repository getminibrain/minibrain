import {
    IconChevronDown,
    IconKey,
    IconPencil,
    IconPlus,
    IconUserCheck,
    IconUserOff,
    IconUserPlus,
    IconUsers,
    IconX,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    CheckboxSelect,
    ChipInput,
    ClearFilters,
    CodeBlock,
    ConfirmDialog,
    DataGrid,
    DataGridDetail,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuTrigger,
    FilterCount,
    Input,
    RadioCard,
    RadioCards,
    RowAction,
    SearchInput,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tip,
    useToast,
} from "obp-ui";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
    ACCOUNTS_BY_NAME,
    type AccountFilters,
    type AccountInfo,
    type AccountRoleFilter,
    type AccountSort,
    type AccountSortKey,
    type AccountStatusFilter,
    type PasswordLink,
    type Role,
    authKeys,
    useAccountList,
    usePerson,
} from "~/api/authQueries";
import { api, unwrap } from "~/api/client";
import { ConfigText } from "~/components/ConfigText";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SettingsSection } from "~/components/SettingsSection";
import { When } from "~/components/When";
import { ROLE_LABELS, SOURCE_LABELS } from "~/lib/access";
import { count, plural } from "~/lib/format";
import { sortFrom, sortSearch, sortingOf } from "~/lib/listSort";
import { relativeTime } from "~/lib/time";
import { ACCOUNTS } from "~/pages/settings/settingsIndex";

type RoleChoice = Role | "none";

const PEOPLE = ACCOUNTS.people;
const SHOWN_GROUPS = 2;
const NO_FILTERS: AccountFilters = { roles: [], statuses: [] };

const ROLE_CHOICES: { value: RoleChoice; label: string; description: string }[] = [
    { value: "viewer", label: "Viewer", description: "Sees models, scores and deployments" },
    { value: "builder", label: "Builder", description: "Also works with data, trains and deploys" },
    { value: "admin", label: "Admin", description: "Also runs security, accounts and settings" },
    { value: "none", label: "No role", description: "Signs in but sees nothing" },
];

const ROLE_FILTERS: { value: AccountRoleFilter; label: string }[] = [
    { value: "admin", label: "Admin" },
    { value: "builder", label: "Builder" },
    { value: "viewer", label: "Viewer" },
    { value: "none", label: "No role" },
];

const ACCOUNT_STATE = {
    active: { variant: "success", label: "Active" },
    invited: { variant: "info", label: "Invited" },
    no_role: { variant: "warning", label: "No role" },
    off: { variant: "neutral", label: "Off" },
} as const;

const STATUS_FILTERS: { value: AccountStatusFilter; label: string }[] = [
    { value: "active", label: "Active" },
    { value: "invited", label: "Invited" },
    { value: "no_role", label: "No role" },
    { value: "off", label: "Off" },
];

const ACCOUNT_SORTS: AccountSortKey[] = ["name", "source", "last", "created"];

function useRefreshAccounts() {
    const client = useQueryClient();
    return useCallback(() => client.invalidateQueries({ queryKey: authKeys.accounts }), [client]);
}

function who(person: AccountInfo): string {
    return person.email ?? person.name;
}

function accountState(person: AccountInfo): keyof typeof ACCOUNT_STATE {
    if (person.disabled) {
        return "off";
    }
    if (person.link_pending && !person.password_set) {
        return "invited";
    }
    return person.role == null ? "no_role" : "active";
}

function roleHint(value: RoleChoice): string {
    return ROLE_CHOICES.find((choice) => choice.value === value)?.description ?? "";
}

function RoleSelect({
    id,
    value,
    onChange,
}: {
    id: string;
    value: RoleChoice;
    onChange: (value: RoleChoice) => void;
}) {
    return (
        <Select value={value} onValueChange={(next) => onChange(next as RoleChoice)}>
            <SelectTrigger id={id} className="w-full">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {ROLE_CHOICES.filter((choice) => choice.value !== "none").map((choice) => (
                    <SelectItem key={choice.value} value={choice.value}>
                        {choice.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function AddPersonDialog({
    open,
    onOpenChange,
    onLink,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onLink: (link: PasswordLink) => void;
}) {
    const refresh = useRefreshAccounts();
    const [email, setEmail] = useState("");
    const [name, setName] = useState("");
    const [role, setRole] = useState<RoleChoice>("builder");
    useEffect(() => {
        if (open) {
            setEmail("");
            setName("");
            setRole("builder");
        }
    }, [open]);
    const add = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/accounts", {
                    body: { email, name, role: role === "none" ? "viewer" : role },
                }),
            ),
        onSuccess: async (link) => {
            await refresh();
            onLink(link);
            onOpenChange(false);
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        add.mutate();
    };
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <form onSubmit={submit} className="contents">
                    <DialogHeader>
                        <DialogTitle>Invite person</DialogTitle>
                        <DialogDescription>
                            They get a link to choose their own password. You see the link once.
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="compact">
                        <FormRow id="person-email" label="Email">
                            <Input
                                id="person-email"
                                type="email"
                                value={email}
                                onChange={(event) => setEmail(event.target.value)}
                                required
                                autoFocus
                            />
                        </FormRow>
                        <FormRow id="person-name" label="Name">
                            <Input
                                id="person-name"
                                value={name}
                                onChange={(event) => setName(event.target.value)}
                            />
                        </FormRow>
                        <FormRow id="person-role" label="Role" align="start">
                            <FormControl width="full" hint={roleHint(role)}>
                                <RoleSelect id="person-role" value={role} onChange={setRole} />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={add.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            <IconX />
                            Cancel
                        </Button>
                        <Button type="submit" loading={add.isPending}>
                            <IconUserPlus />
                            Invite
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

function lockedReason(person: AccountInfo): string {
    return person.admin_listed
        ? "Listed in auth.admins in minibrain.yaml."
        : `Groups ${person.groups.join(", ")} map to this role in minibrain.yaml.`;
}

function KnownGroups({
    known,
    value,
    onAdd,
}: {
    known: string[];
    value: string[];
    onAdd: (group: string) => void;
}) {
    const left = known.filter((group) => !value.includes(group));
    if (left.length === 0) {
        return null;
    }
    return (
        <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm text-muted-foreground">In use:</span>
            {left.map((group) => (
                <Button
                    key={group}
                    type="button"
                    variant="outline"
                    size="xs"
                    onClick={() => onAdd(group)}
                    aria-label={`Add group ${group}`}
                >
                    <IconPlus />
                    {group}
                </Button>
            ))}
        </div>
    );
}

function EditPersonDialog({
    person,
    known,
    onOpenChange,
}: {
    person: AccountInfo | null;
    known: string[];
    onOpenChange: (open: boolean) => void;
}) {
    const refresh = useRefreshAccounts();
    const [name, setName] = useState("");
    const [role, setRole] = useState<RoleChoice>("viewer");
    const [groups, setGroups] = useState<string[]>([]);
    useEffect(() => {
        if (person) {
            setName(person.name);
            setRole(person.role ?? "none");
            setGroups(person.access_groups);
        }
    }, [person]);
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PATCH("/api/accounts/{account_id}", {
                    params: { path: { account_id: person?.id ?? 0 } },
                    body: person?.role_locked
                        ? { name, access_groups: groups }
                        : { name, role, access_groups: groups },
                }),
            ),
        onSuccess: async () => {
            await refresh();
            onOpenChange(false);
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    const admin = (person?.role_locked ? person.role : role) === "admin";
    const provided = person ? person.groups.filter((group) => !groups.includes(group)) : [];
    return (
        <Dialog open={person !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-lg">
                <form onSubmit={submit} className="contents">
                    <DialogHeader>
                        <DialogTitle>{person?.name ?? ""}</DialogTitle>
                        <DialogDescription>
                            {person
                                ? [
                                      person.email,
                                      SOURCE_LABELS[person.source] ?? person.source,
                                      person.last_sign_in_at
                                          ? `signed in ${relativeTime(person.last_sign_in_at)}`
                                          : "never signed in",
                                  ]
                                      .filter(Boolean)
                                      .join(" · ")
                                : ""}
                        </DialogDescription>
                    </DialogHeader>
                    <div className="flex flex-col gap-field">
                        <div className="flex flex-col gap-label">
                            <label htmlFor="edit-name" className="font-medium">
                                Name
                            </label>
                            <Input
                                id="edit-name"
                                value={name}
                                onChange={(event) => setName(event.target.value)}
                            />
                        </div>
                        <div className="flex flex-col gap-label">
                            <span className="font-medium">Role</span>
                            {person?.role_locked ? (
                                <p className="flex flex-wrap items-center gap-2">
                                    <span>
                                        {person.role ? ROLE_LABELS[person.role] : "No role"}
                                    </span>
                                    <Badge variant="neutral">
                                        {person.admin_listed
                                            ? "From minibrain.yaml"
                                            : "From groups"}
                                    </Badge>
                                    <span className="text-sm text-muted-foreground">
                                        <ConfigText text={lockedReason(person)} />
                                    </span>
                                </p>
                            ) : (
                                <RadioCards
                                    value={role}
                                    onValueChange={(next) => setRole(next as RoleChoice)}
                                    aria-label="Role"
                                >
                                    {ROLE_CHOICES.map((choice) => (
                                        <RadioCard
                                            key={choice.value}
                                            value={choice.value}
                                            title={choice.label}
                                            description={choice.description}
                                        />
                                    ))}
                                </RadioCards>
                            )}
                        </div>
                        <div className="flex flex-col gap-label">
                            <label htmlFor="edit-groups" className="font-medium">
                                Access groups
                            </label>
                            {admin ? (
                                <p className="text-muted-foreground">
                                    Admins read every document; groups apply if the role changes.
                                </p>
                            ) : null}
                            <ChipInput
                                id="edit-groups"
                                className="max-h-24"
                                value={groups}
                                onValueChange={setGroups}
                                placeholder="Type a group, then Enter"
                            />
                            <KnownGroups
                                known={known}
                                value={groups}
                                onAdd={(group) => setGroups([...groups, group])}
                            />
                            {provided.length > 0 && (
                                <p className="text-sm text-muted-foreground">
                                    {`From their identity provider: ${provided.join(", ")}`}
                                </p>
                            )}
                        </div>
                    </div>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            <IconX />
                            Cancel
                        </Button>
                        <Button type="submit" loading={save.isPending}>
                            Save
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

function LinkNotice({ link, onDismiss }: { link: PasswordLink; onDismiss: () => void }) {
    const url = `${window.location.origin}${link.path}`;
    return (
        <div className="flex flex-col gap-2 rounded-md border border-success/40 bg-success-soft p-3">
            <div className="font-semibold">
                {`Send this link to ${who(link.account)}. It sets their password, works once and expires ${relativeTime(link.expires_at)}. It is not shown again.`}
            </div>
            <div className="flex items-center gap-2">
                <CodeBlock code={url} copyLabel="Copy link" wrap className="flex-1" />
                <Button size="xs" variant="ghost" onClick={onDismiss}>
                    Done
                </Button>
            </div>
        </div>
    );
}

function keysGone(people: AccountInfo[]): string {
    const keys = people.reduce((sum, person) => sum + person.api_keys, 0);
    if (keys === 0) {
        return "";
    }
    return ` ${plural(keys, "API key")} they created ${keys === 1 ? "is" : "are"} deleted and stop working at once; turning back on does not restore ${keys === 1 ? "it" : "them"}.`;
}

function TurnOffDialog({
    people,
    onOpenChange,
    onConfirm,
}: {
    people: AccountInfo[] | null;
    onOpenChange: (open: boolean) => void;
    onConfirm: (people: AccountInfo[]) => Promise<unknown>;
}) {
    const [shown, setShown] = useState(people ?? []);
    useEffect(() => {
        if (people) {
            setShown(people);
        }
    }, [people]);
    const title =
        shown.length === 1
            ? `Turn off ${who(shown[0])}?`
            : `Turn off ${plural(shown.length, "account")}?`;
    return (
        <ConfirmDialog
            open={people !== null}
            onOpenChange={onOpenChange}
            title={title}
            description={`Signed out everywhere; no sign-in until turned on again.${keysGone(shown)}`}
            confirmLabel="Turn off"
            destructive
            onConfirm={() => (people ? onConfirm(people).catch(() => undefined) : undefined)}
        />
    );
}

function RoleCell({ person }: { person: AccountInfo }) {
    const label = person.role ? (
        ROLE_LABELS[person.role]
    ) : (
        <span className="text-muted-foreground">None</span>
    );
    if (!person.role_locked) {
        return label;
    }
    return (
        <span className="flex items-center gap-2">
            {label}
            <Tip tip={<ConfigText text={lockedReason(person)} />}>
                <button type="button" className="rounded-sm">
                    <Badge variant="neutral">{person.admin_listed ? "yaml" : "Groups"}</Badge>
                </button>
            </Tip>
        </span>
    );
}

function GroupsCell({ person }: { person: AccountInfo }) {
    if (person.role === "admin") {
        return <span className="text-muted-foreground">All documents</span>;
    }
    const all = [...new Set([...person.access_groups, ...person.groups])];
    if (all.length === 0) {
        return <span className="text-muted-foreground">None</span>;
    }
    const shown = all.slice(0, SHOWN_GROUPS);
    const rest = all.slice(SHOWN_GROUPS);
    return (
        <span className="flex min-w-0 items-center gap-1">
            {shown.map((group) => (
                <Badge
                    key={group}
                    variant={person.access_groups.includes(group) ? "outline" : "neutral"}
                    className="max-w-28 truncate"
                >
                    {group}
                </Badge>
            ))}
            {rest.length > 0 && (
                <Tip tip={rest.join(", ")}>
                    <button type="button" className="rounded-sm">
                        <Badge
                            variant="neutral"
                            className="tabular-nums"
                        >{`+${rest.length}`}</Badge>
                    </button>
                </Tip>
            )}
        </span>
    );
}

const COLUMNS: ColumnDef<AccountInfo, unknown>[] = [
    {
        header: "Person",
        meta: { description: "The person's name, with their email when it differs." },
        id: "name",
        accessorFn: (row) => row.name.toLowerCase(),
        cell: ({ row }) => (
            <span className="flex min-w-0 max-w-80 flex-col">
                <span className="truncate">{row.original.name}</span>
                {row.original.email && row.original.email !== row.original.name && (
                    <DataGridDetail className="truncate text-sm text-muted-foreground">
                        {row.original.email}
                    </DataGridDetail>
                )}
            </span>
        ),
    },
    {
        header: "Role",
        meta: {
            description:
                "Viewer, Builder or Admin; Groups or yaml marks a role set by their identity provider's groups or minibrain.yaml.",
        },
        id: "role",
        enableSorting: false,
        cell: ({ row }) => <RoleCell person={row.original} />,
    },
    {
        header: "Access groups",
        meta: {
            description:
                "The documents' access groups they read: outlined when given here, grey when from their identity provider. Admins read every document.",
        },
        id: "groups",
        enableSorting: false,
        cell: ({ row }) => <GroupsCell person={row.original} />,
    },
    {
        header: "Signs in with",
        meta: { description: "How the person signs in: a password, single sign-on or a proxy." },
        id: "source",
        accessorFn: (row) => SOURCE_LABELS[row.source] ?? row.source,
    },
    {
        header: "Last sign-in",
        meta: { description: "When the person last signed in; Never when they have not yet." },
        id: "last",
        accessorFn: (row) => row.last_sign_in_at ?? "",
        cell: ({ row }) => <When value={row.original.last_sign_in_at} empty="Never" />,
    },
    {
        header: "Status",
        meta: {
            description:
                "Active, Invited until they set a password, No role until given one, or Off when turned off.",
        },
        id: "status",
        enableSorting: false,
        cell: ({ row }) => {
            const state = ACCOUNT_STATE[accountState(row.original)];
            return <Badge variant={state.variant}>{state.label}</Badge>;
        },
    },
];

function personId(row: AccountInfo): string {
    return String(row.id);
}

function personLabel(row: AccountInfo): string {
    return who(row);
}

function facet<T extends string>(
    items: { value: T; label: string }[],
    counts: Record<string, number>,
    chosen: T[],
) {
    return items
        .filter((item) => (counts[item.value] ?? 0) > 0 || chosen.includes(item.value))
        .map((item) => ({ ...item, count: counts[item.value] ?? 0 }));
}

function SelectionBar({
    people,
    me,
    busy,
    onRole,
    onTurnOff,
    onTurnOn,
    onClear,
}: {
    people: AccountInfo[];
    me: number | undefined;
    busy: boolean;
    onRole: (role: RoleChoice) => void;
    onTurnOff: () => void;
    onTurnOn: () => void;
    onClear: () => void;
}) {
    const off = people.filter((person) => person.disabled).length;
    const mine = people.some((person) => person.id === me);
    return (
        <div className="flex min-h-8 flex-wrap items-center gap-2">
            <span className="font-medium tabular-nums">{`${count(people.length)} selected`}</span>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button variant="outline" disabled={busy}>
                        <IconUsers />
                        Change role
                        <IconChevronDown />
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start" className="w-64">
                    <DropdownMenuLabel>Set role</DropdownMenuLabel>
                    {ROLE_CHOICES.map((choice) => (
                        <DropdownMenuItem key={choice.value} onSelect={() => onRole(choice.value)}>
                            <span className="flex flex-col">
                                <span>{choice.label}</span>
                                <span className="text-sm text-muted-foreground">
                                    {choice.description}
                                </span>
                            </span>
                        </DropdownMenuItem>
                    ))}
                </DropdownMenuContent>
            </DropdownMenu>
            {off < people.length && (
                <Tip tip={mine ? "Your own account stays on." : ""}>
                    <span>
                        <Button variant="destructive-outline" disabled={busy} onClick={onTurnOff}>
                            <IconUserOff />
                            Turn off
                        </Button>
                    </span>
                </Tip>
            )}
            {off > 0 && (
                <Button variant="outline" disabled={busy} onClick={onTurnOn}>
                    <IconUserCheck />
                    Turn on
                </Button>
            )}
            <Button variant="ghost" onClick={onClear}>
                <IconX />
                Clear selection
            </Button>
        </div>
    );
}

type BulkBody = { role?: RoleChoice; disabled?: boolean };

function useBulk(onDone: () => void) {
    const refresh = useRefreshAccounts();
    const toast = useToast();
    return useMutation({
        mutationFn: ({ people, body }: { people: AccountInfo[]; body: BulkBody }) =>
            unwrap(
                api.POST("/api/accounts/bulk", {
                    body: { ids: people.map((person) => person.id), ...body },
                }),
            ),
        onSuccess: async (result) => {
            await refresh();
            onDone();
            const left = result.refused.map((item) => `${item.name}: ${item.reason}`).join(" ");
            toast({
                title: `${plural(result.changed, "account")} changed`,
                description: left ? `Left as they were. ${left}` : undefined,
                tone: result.refused.length > 0 ? "warning" : "success",
            });
        },
        onError: (error) =>
            toast({ title: "Nothing changed", description: error.message, tone: "destructive" }),
    });
}

function PersonActions({
    person,
    me,
    onEdit,
    onLink,
    onToggle,
}: {
    person: AccountInfo;
    me: boolean;
    onEdit: () => void;
    onLink: () => void;
    onToggle: () => void;
}) {
    return (
        <>
            <RowAction label={`Edit ${who(person)}`} icon={<IconPencil />} onClick={onEdit} />
            {person.source === "local" && !person.disabled && (
                <RowAction label="New password link" icon={<IconKey />} onClick={onLink} />
            )}
            {person.disabled ? (
                <RowAction label="Turn on" icon={<IconUserCheck />} onClick={onToggle} />
            ) : (
                <RowAction
                    label="Turn off and sign out"
                    icon={<IconUserOff />}
                    destructive
                    blocked={me ? "this is your own account" : null}
                    onClick={onToggle}
                />
            )}
        </>
    );
}

export function People() {
    const refresh = useRefreshAccounts();
    const me = usePerson();
    const [search, setSearch] = useState("");
    const [sort, setSort] = useState<AccountSort>(ACCOUNTS_BY_NAME);
    const [filters, setFilters] = useState<AccountFilters>(NO_FILTERS);
    const list = useAccountList(search, sort, filters);
    const [selected, setSelected] = useState<string[]>([]);
    const [adding, setAdding] = useState(false);
    const [editing, setEditing] = useState<AccountInfo | null>(null);
    const [link, setLink] = useState<PasswordLink | null>(null);
    const [turningOff, setTurningOff] = useState<AccountInfo[] | null>(null);
    const bulk = useBulk(() => setSelected([]));
    const newLink = useMutation({
        mutationFn: (person: AccountInfo) =>
            unwrap(
                api.POST("/api/accounts/{account_id}/password-link", {
                    params: { path: { account_id: person.id } },
                }),
            ),
        onSuccess: async (created) => {
            setLink(created);
            await refresh();
        },
    });
    const turnOn = useMutation({
        mutationFn: (person: AccountInfo) =>
            unwrap(
                api.PATCH("/api/accounts/{account_id}", {
                    params: { path: { account_id: person.id } },
                    body: { disabled: false },
                }),
            ),
        onSuccess: refresh,
    });
    const chosen = useMemo(
        () => list.rows.filter((row) => selected.includes(String(row.id))),
        [list.rows, selected],
    );
    const filtering = filters.roles.length + filters.statuses.length > 0 || search.trim() !== "";
    const clear = () => {
        setFilters(NO_FILTERS);
        setSearch("");
    };
    const rowActions = useCallback(
        (row: AccountInfo) => (
            <PersonActions
                person={row}
                me={row.id === me?.id}
                onEdit={() => setEditing(row)}
                onLink={() => newLink.mutate(row)}
                onToggle={() => (row.disabled ? turnOn.mutate(row) : setTurningOff([row]))}
            />
        ),
        [me?.id, newLink.mutate, turnOn.mutate],
    );
    const sorting = useMemo(() => sortingOf(sort), [sort]);
    return (
        <SettingsSection
            icon={IconUsers}
            anchor={PEOPLE.anchor}
            title={PEOPLE.title}
            description="Everyone who can sign in. Turning someone off signs them out at once and deletes the API keys they created."
            flush
        >
            <div className="border-b p-4">
                {chosen.length > 0 ? (
                    <SelectionBar
                        people={chosen}
                        me={me?.id}
                        busy={bulk.isPending}
                        onRole={(role) => bulk.mutate({ people: chosen, body: { role } })}
                        onTurnOff={() => setTurningOff(chosen)}
                        onTurnOn={() => bulk.mutate({ people: chosen, body: { disabled: false } })}
                        onClear={() => setSelected([])}
                    />
                ) : (
                    <div className="flex min-h-8 flex-wrap items-center gap-2">
                        <SearchInput
                            aria-label="Search accounts"
                            placeholder="Search by name or email"
                            value={search}
                            onValueChange={setSearch}
                            className="w-full min-w-40 max-w-64 flex-1"
                        />
                        <CheckboxSelect
                            label="Role"
                            allLabel="Any role"
                            noun="roles"
                            options={facet(ROLE_FILTERS, list.roles, filters.roles)}
                            value={filters.roles}
                            onValueChange={(roles) =>
                                setFilters({ ...filters, roles: roles as AccountRoleFilter[] })
                            }
                        />
                        <CheckboxSelect
                            label="Status"
                            allLabel="Any status"
                            noun="statuses"
                            options={facet(STATUS_FILTERS, list.statuses, filters.statuses)}
                            value={filters.statuses}
                            onValueChange={(statuses) =>
                                setFilters({
                                    ...filters,
                                    statuses: statuses as AccountStatusFilter[],
                                })
                            }
                        />
                        <ClearFilters shown={filtering} onClear={clear} />
                        <FilterCount
                            shown={list.total}
                            total={list.all}
                            noun="person"
                            plural="people"
                        />
                        <Button
                            variant="outline"
                            className="ml-auto"
                            onClick={() => setAdding(true)}
                        >
                            <IconUserPlus />
                            {PEOPLE.settings.invite.label}
                        </Button>
                    </div>
                )}
            </div>
            {(link || list.error || newLink.error || turnOn.error) && (
                <div className="flex flex-col gap-3 border-b p-4">
                    {link && <LinkNotice link={link} onDismiss={() => setLink(null)} />}
                    <ErrorLine error={list.error ?? newLink.error ?? turnOn.error} />
                </div>
            )}
            <DataGrid
                columns={COLUMNS}
                rows={list.rows}
                getRowId={personId}
                rowLabel={personLabel}
                onOpen={setEditing}
                selectedIds={selected}
                onSelectedIdsChange={setSelected}
                loading={list.isPending}
                loadingLabel="Loading accounts"
                sorting={sorting}
                onSortingChange={(next) =>
                    setSort(
                        sortFrom(
                            ACCOUNT_SORTS,
                            ACCOUNTS_BY_NAME,
                            sortSearch(next, ACCOUNTS_BY_NAME),
                        ),
                    )
                }
                hasMore={list.hasMore}
                loadingMore={list.loadingMore}
                onLoadMore={list.loadMore}
                total={list.total}
                empty={
                    filtering ? (
                        <span className="inline-flex items-center gap-2">
                            No account matches these filters.
                            <Button variant="outline" onClick={clear}>
                                Clear filters
                            </Button>
                        </span>
                    ) : (
                        "No accounts yet."
                    )
                }
                rowActions={rowActions}
            />
            <TurnOffDialog
                people={turningOff}
                onOpenChange={(open) => !open && setTurningOff(null)}
                onConfirm={(people) =>
                    bulk
                        .mutateAsync({ people, body: { disabled: true } })
                        .then(() => setTurningOff(null))
                }
            />
            <AddPersonDialog open={adding} onOpenChange={setAdding} onLink={setLink} />
            <EditPersonDialog
                person={editing}
                known={list.groups}
                onOpenChange={(open) => !open && setEditing(null)}
            />
        </SettingsSection>
    );
}
