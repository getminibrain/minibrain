import { IconDots, IconKey, IconUserPlus, IconUsers } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    ChipInput,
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
    DropdownMenuSeparator,
    DropdownMenuTrigger,
    Input,
    SearchInput,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SettingsGroup,
    SettingsRow,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    Tip,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type FormEvent, useEffect, useState } from "react";
import {
    ACCOUNTS_BY_NAME,
    type AccountInfo,
    type AccountSort,
    type AccountSortKey,
    type PasswordLink,
    type Role,
    authKeys,
    useAccountList,
    useAccounts,
    usePerson,
    useSession,
} from "~/api/authQueries";
import { api, unwrap } from "~/api/client";
import { ConfigText } from "~/components/ConfigText";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { When } from "~/components/When";
import { ROLE_LABELS, SOURCE_LABELS, roleRank } from "~/lib/access";
import { count } from "~/lib/format";
import { sortFrom, sortSearch, sortingOf } from "~/lib/listSort";
import { relativeTime, timeValue } from "~/lib/time";
import { ACCOUNTS } from "~/pages/settings/settingsIndex";

type RoleChoice = Role | "none";

const PEOPLE = ACCOUNTS.people;
const SIGN_IN = ACCOUNTS.signIn.settings;

const ROLE_CHOICES: { value: RoleChoice; label: string; description: string }[] = [
    { value: "viewer", label: "Viewer", description: "Sees models, scores and deployments" },
    { value: "builder", label: "Builder", description: "Also works with data, trains and deploys" },
    { value: "admin", label: "Admin", description: "Also runs security, accounts and settings" },
    { value: "none", label: "No role", description: "Signs in but sees nothing" },
];

function useRefreshAccounts() {
    const client = useQueryClient();
    return () => client.invalidateQueries({ queryKey: authKeys.accounts });
}

function RoleSelect({
    id,
    value,
    onChange,
    allowNone,
}: {
    id: string;
    value: RoleChoice;
    onChange: (value: RoleChoice) => void;
    allowNone: boolean;
}) {
    return (
        <Select value={value} onValueChange={(next) => onChange(next as RoleChoice)}>
            <SelectTrigger id={id} className="w-full">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {ROLE_CHOICES.filter((choice) => allowNone || choice.value !== "none").map(
                    (choice) => (
                        <SelectItem key={choice.value} value={choice.value}>
                            {choice.label}
                        </SelectItem>
                    ),
                )}
            </SelectContent>
        </Select>
    );
}

function roleHint(value: RoleChoice): string {
    return ROLE_CHOICES.find((choice) => choice.value === value)?.description ?? "";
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
                                <RoleSelect
                                    id="person-role"
                                    value={role}
                                    onChange={setRole}
                                    allowNone={false}
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={add.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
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

function EditPersonDialog({
    person,
    onOpenChange,
}: {
    person: AccountInfo | null;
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
    return (
        <Dialog open={person !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <form onSubmit={submit} className="contents">
                    <DialogHeader>
                        <DialogTitle>{`Edit ${person?.email ?? person?.name ?? ""}`}</DialogTitle>
                        <DialogDescription>Changes apply to their next request.</DialogDescription>
                    </DialogHeader>
                    <FormRows labels="compact">
                        <FormRow id="edit-name" label="Name">
                            <Input
                                id="edit-name"
                                value={name}
                                onChange={(event) => setName(event.target.value)}
                            />
                        </FormRow>
                        <FormRow id="edit-role" label="Role" align="start">
                            <FormControl
                                width="full"
                                hint={
                                    <ConfigText
                                        text={
                                            person?.admin_listed
                                                ? "Listed in auth.admins in minibrain.yaml."
                                                : person?.role_locked
                                                  ? "Set by their identity provider groups in minibrain.yaml."
                                                  : roleHint(role)
                                        }
                                    />
                                }
                            >
                                {person?.role_locked ? (
                                    <Input
                                        id="edit-role"
                                        value={person.role ? ROLE_LABELS[person.role] : "No role"}
                                        readOnly
                                        disabled
                                    />
                                ) : (
                                    <RoleSelect
                                        id="edit-role"
                                        value={role}
                                        onChange={setRole}
                                        allowNone
                                    />
                                )}
                            </FormControl>
                        </FormRow>
                        <FormRow
                            id="edit-groups"
                            label="Groups"
                            tip="Access groups: they read documents in these groups. Admins read every document."
                            align="start"
                        >
                            <FormControl
                                width="full"
                                hint={
                                    person && person.groups.length > 0
                                        ? `Also from their identity provider: ${person.groups.join(", ")}.`
                                        : undefined
                                }
                            >
                                <ChipInput
                                    id="edit-groups"
                                    className="max-h-24"
                                    value={groups}
                                    onValueChange={setGroups}
                                    placeholder="Type a group, then Enter"
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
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
    const who = link.account.email ?? link.account.name;
    return (
        <div className="flex flex-col gap-2 rounded-md border border-success/40 bg-success-soft p-3">
            <div className="font-semibold">
                {`Send this link to ${who}. It sets their password, works once and expires ${relativeTime(link.expires_at)}. It is not shown again.`}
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

const ACCOUNT_STATE = {
    active: { rank: 0, variant: "success", label: "Active" },
    invited: { rank: 1, variant: "info", label: "Invited" },
    no_role: { rank: 2, variant: "warning", label: "No role" },
    off: { rank: 3, variant: "neutral", label: "Off" },
} as const;

function accountState(person: AccountInfo): keyof typeof ACCOUNT_STATE {
    if (person.disabled) {
        return "off";
    }
    if (person.link_pending && !person.password_set) {
        return "invited";
    }
    return person.role == null ? "no_role" : "active";
}

function StatusBadge({ person }: { person: AccountInfo }) {
    const state = ACCOUNT_STATE[accountState(person)];
    return <Badge variant={state.variant}>{state.label}</Badge>;
}

function PersonMenu({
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
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Actions for ${person.email ?? person.name}`}
                >
                    <IconDots />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
                <DropdownMenuItem onSelect={onEdit}>Edit name, role and groups</DropdownMenuItem>
                {person.source === "local" && !person.disabled && (
                    <DropdownMenuItem onSelect={onLink}>New password link</DropdownMenuItem>
                )}
                {!me && (
                    <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem
                            variant={person.disabled ? "default" : "destructive"}
                            onSelect={onToggle}
                        >
                            {person.disabled ? "Turn on" : "Turn off and sign out"}
                        </DropdownMenuItem>
                    </>
                )}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function keysGone(person: AccountInfo): string {
    if (person.api_keys === 0) {
        return "They have no API keys.";
    }
    const keys = person.api_keys === 1 ? "The API key" : `All ${count(person.api_keys)} API keys`;
    return `${keys} they created ${person.api_keys === 1 ? "is" : "are"} deleted and stop working at once; turning the account back on does not restore ${person.api_keys === 1 ? "it" : "them"}.`;
}

function TurnOffDialog({
    person,
    onOpenChange,
    onConfirm,
}: {
    person: AccountInfo | null;
    onOpenChange: (open: boolean) => void;
    onConfirm: (person: AccountInfo) => Promise<unknown>;
}) {
    const [shown, setShown] = useState(person);
    useEffect(() => {
        if (person) {
            setShown(person);
        }
    }, [person]);
    const who = shown ? (shown.email ?? shown.name) : "";
    return (
        <ConfirmDialog
            open={person !== null}
            onOpenChange={onOpenChange}
            title={`Turn off ${who}?`}
            description={
                shown
                    ? `${who} is signed out everywhere and cannot sign in until you turn the account on again. ${keysGone(shown)}`
                    : ""
            }
            confirmLabel="Turn off"
            destructive
            onConfirm={() => (person ? onConfirm(person).catch(() => undefined) : undefined)}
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
            <Tooltip>
                <TooltipTrigger asChild>
                    <button type="button" className="rounded-sm">
                        <Badge variant="neutral">
                            {person.admin_listed ? "From minibrain.yaml" : "From groups"}
                        </Badge>
                    </button>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs whitespace-normal">
                    <ConfigText
                        text={
                            person.admin_listed
                                ? "Listed in auth.admins in minibrain.yaml."
                                : `Groups ${person.groups.join(", ")} map to this role in minibrain.yaml.`
                        }
                    />
                </TooltipContent>
            </Tooltip>
        </span>
    );
}

function GroupsCell({ person }: { person: AccountInfo }) {
    if (person.role === "admin") {
        return <span className="text-muted-foreground">All documents</span>;
    }
    const given = person.access_groups;
    const provided = person.groups.filter((group) => !given.includes(group));
    if (given.length === 0 && provided.length === 0) {
        return <span className="text-muted-foreground">None</span>;
    }
    return (
        <span className="flex min-w-0 flex-wrap items-center gap-1">
            {given.map((group) => (
                <Badge key={group} variant="outline">
                    {group}
                </Badge>
            ))}
            {provided.length > 0 && (
                <Tip tip={`From the identity provider: ${provided.join(", ")}`}>
                    <Badge variant="neutral">{`+${provided.length} from provider`}</Badge>
                </Tip>
            )}
        </span>
    );
}

function columns(): ColumnDef<AccountInfo, unknown>[] {
    return [
        {
            header: "Person",
            meta: { description: "The person's name, with their email when it differs." },
            id: "name",
            accessorFn: (row) => row.name.toLowerCase(),
            cell: ({ row }) => (
                <span className="flex min-w-0 max-w-80 flex-col">
                    <span className="truncate">{row.original.name}</span>
                    {row.original.email && row.original.email !== row.original.name && (
                        <DataGridDetail className="truncate">{row.original.email}</DataGridDetail>
                    )}
                </span>
            ),
        },
        {
            header: "Role",
            meta: {
                description:
                    "Viewer, Builder or Admin; a badge marks a role set by minibrain.yaml or by their groups.",
            },
            id: "role",
            enableSorting: false,
            accessorFn: (row) => roleRank(row.role),
            cell: ({ row }) => <RoleCell person={row.original} />,
        },
        {
            header: "Access groups",
            meta: {
                description:
                    "The documents' access groups they read: given here or by their identity provider. Admins read every document.",
            },
            id: "groups",
            enableSorting: false,
            cell: ({ row }) => <GroupsCell person={row.original} />,
        },
        {
            header: "Signs in with",
            meta: {
                description: "How the person signs in: a password, single sign-on or a proxy.",
            },
            id: "source",
            accessorFn: (row) => SOURCE_LABELS[row.source] ?? row.source,
        },
        {
            header: "Last sign-in",
            meta: { description: "When the person last signed in; Never when they have not yet." },
            id: "last",
            accessorFn: (row) => timeValue(row.last_sign_in_at),
            sortUndefined: "last",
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
            accessorFn: (row) => ACCOUNT_STATE[accountState(row)].rank,
            cell: ({ row }) => <StatusBadge person={row.original} />,
        },
    ];
}

const ACCOUNT_SORTS: AccountSortKey[] = ["name", "source", "last", "created"];

function People() {
    const refresh = useRefreshAccounts();
    const me = usePerson();
    const [search, setSearch] = useState("");
    const [sort, setSort] = useState<AccountSort>(ACCOUNTS_BY_NAME);
    const list = useAccountList(search, sort);
    const [adding, setAdding] = useState(false);
    const [editing, setEditing] = useState<AccountInfo | null>(null);
    const [link, setLink] = useState<PasswordLink | null>(null);
    const [turningOff, setTurningOff] = useState<AccountInfo | null>(null);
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
    const toggle = useMutation({
        mutationFn: (person: AccountInfo) =>
            unwrap(
                api.PATCH("/api/accounts/{account_id}", {
                    params: { path: { account_id: person.id } },
                    body: { disabled: !person.disabled },
                }),
            ),
        onSuccess: refresh,
    });
    return (
        <SettingsSection
            icon={IconUsers}
            anchor={PEOPLE.anchor}
            title={PEOPLE.title}
            description="Everyone who can sign in. Turning someone off signs them out at once and deletes the API keys they created."
            actions={
                <Button variant="outline" onClick={() => setAdding(true)}>
                    <IconUserPlus />
                    {PEOPLE.settings.invite.label}
                </Button>
            }
            flush
        >
            <div className="border-b p-4">
                <SearchInput
                    aria-label="Search accounts"
                    placeholder="Search by name or email"
                    value={search}
                    onValueChange={setSearch}
                    className="max-w-xs"
                />
            </div>
            {(link || list.error || newLink.error || toggle.error) && (
                <div className="flex flex-col gap-3 border-b p-4">
                    {link && <LinkNotice link={link} onDismiss={() => setLink(null)} />}
                    <ErrorLine error={list.error ?? newLink.error ?? toggle.error} />
                </div>
            )}
            <DataGrid
                columns={columns()}
                rows={list.rows}
                getRowId={(row) => String(row.id)}
                loading={list.isPending}
                loadingLabel="Loading accounts"
                sorting={sortingOf(sort)}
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
                    list.searched ? `No account matches “${list.searched}”.` : "No accounts yet."
                }
                rowActions={(row) => (
                    <PersonMenu
                        person={row}
                        me={row.id === me?.id}
                        onEdit={() => setEditing(row)}
                        onLink={() => newLink.mutate(row)}
                        onToggle={() => (row.disabled ? toggle.mutate(row) : setTurningOff(row))}
                    />
                )}
            />
            <TurnOffDialog
                person={turningOff}
                onOpenChange={(open) => !open && setTurningOff(null)}
                onConfirm={(person) => toggle.mutateAsync(person)}
            />
            <AddPersonDialog open={adding} onOpenChange={setAdding} onLink={setLink} />
            <EditPersonDialog person={editing} onOpenChange={(open) => !open && setEditing(null)} />
        </SettingsSection>
    );
}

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
    const defaultRole =
        info && info.default_role !== "none" ? ROLE_LABELS[info.default_role] : "No role";
    return (
        <SettingsSection
            icon={IconKey}
            anchor={ACCOUNTS.signIn.anchor}
            title={ACCOUNTS.signIn.title}
            description={
                <ConfigText text="Set in minibrain.yaml on the server, so they cannot be changed here." />
            }
        >
            <SettingsGroup>
                <SettingsRow
                    anchor={SIGN_IN.passwords.anchor}
                    label={SIGN_IN.passwords.label}
                    description={
                        methods?.local === false ? (
                            <>
                                {
                                    "No account has a password, so the sign-in page shows only single sign-on. Invite someone here, or run "
                                }
                                <span className="font-mono">minibrain admin create</span>
                                {" on the server, to bring the form back."}
                            </>
                        ) : (
                            SIGN_IN.passwords.description
                        )
                    }
                    control={
                        <Badge variant={methods?.local === false ? "neutral" : "success"}>
                            {methods?.local === false ? "Hidden" : "On"}
                        </Badge>
                    }
                />
                <SettingsRow
                    anchor={SIGN_IN.sso.anchor}
                    label={SIGN_IN.sso.label}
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
                    anchor={SIGN_IN.proxy.anchor}
                    label={SIGN_IN.proxy.label}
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
                <SettingsRow
                    anchor={SIGN_IN.defaultRole.anchor}
                    label={SIGN_IN.defaultRole.label}
                    description={
                        info?.default_role_locked ? (
                            <ConfigText text="Set by auth.default_role in minibrain.yaml." />
                        ) : (
                            "Change it under Security."
                        )
                    }
                    control={<span>{defaultRole}</span>}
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

export function AccountsSettingsPage() {
    return (
        <SettingsLayout
            title="Accounts"
            caption="People who can sign in, their roles and the sources they sign in with."
        >
            <SettingsSections>
                <People />
                <SignInSources />
            </SettingsSections>
        </SettingsLayout>
    );
}
