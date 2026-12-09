import {
    IconDevices,
    IconKey,
    IconPalette,
    IconRocket,
    IconSchool,
    IconServer,
    IconUser,
    type TablerIcon,
} from "@tabler/icons-react";
import {
    Badge,
    Button,
    Input,
    Link,
    SettingsGroup,
    SettingsRow,
    Switch,
    Tip,
    useToast,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import {
    type Profile,
    type SignInSession,
    useChangePassword,
    useEndOtherSessions,
    useEndSession,
    useMySessions,
    usePerson,
    useProfile,
    useRename,
} from "~/api/authQueries";
import {
    type NotificationCategory,
    useMuteCategory,
    useNotificationCategories,
} from "~/api/notificationQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { AnchoredSections, SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { SkeletonRows } from "~/components/Skeletons";
import { ThemeChoice } from "~/components/ThemeChoice";
import { When } from "~/components/When";
import { ROLE_LABELS, SOURCE_LABELS, allows } from "~/lib/access";
import { API_KEYS_PATH } from "~/lib/modelLinks";
import { NOTIFICATIONS_ANCHOR } from "~/lib/settingsPaths";
import { deviceName } from "~/lib/userAgent";
import {
    type SettingsSection as IndexedSection,
    PREFERENCES,
    PROFILE,
} from "~/pages/settings/settingsIndex";

const MIN_PASSWORD = 12;
const PROFILE_FORM = "profile-form";
const PASSWORD_FORM = "password-form";
const NAME_INPUT = "profile-name";
const ABOUT_YOU = PROFILE.profile;
const PASSWORD = PROFILE.password;
const SESSIONS = PROFILE.sessions;
const APPEARANCE = PREFERENCES.appearance;

type Category = NotificationCategory["category"];

type NotificationGroup = {
    section: IndexedSection;
    icon: TablerIcon;
    description: string;
};

const NOTIFICATION_GROUPS = {
    building: {
        section: PREFERENCES.building,
        icon: IconSchool,
        description: "What the bell tells you about training, evaluation and review.",
    },
    running: {
        section: PREFERENCES.running,
        icon: IconRocket,
        description: "What the bell tells you about deploys, live models and API keys.",
    },
    install: {
        section: PREFERENCES.install,
        icon: IconServer,
        description: "What the bell tells you about the platform, downloads and updates.",
    },
} satisfies Record<string, NotificationGroup>;

type GroupKey = keyof typeof NOTIFICATION_GROUPS;

const GROUP_OF: Record<Category, GroupKey> = {
    training: "building",
    evaluation: "building",
    review: "building",
    deploys: "running",
    models: "running",
    keys: "running",
    health: "install",
    downloads: "install",
    updates: "install",
};

const CATEGORY_ORDER = Object.keys(GROUP_OF) as Category[];

function sessionsText(ended: number): string {
    return ended === 1 ? "1 other session" : `${ended} other sessions`;
}

function signInMethod(profile: Profile): string {
    const method = SOURCE_LABELS[profile.source] ?? profile.source;
    return profile.source === "oidc" && profile.provider
        ? `${method} (${profile.provider})`
        : method;
}

function ProfileSection({ profile }: { profile: Profile }) {
    const toast = useToast();
    const rename = useRename();
    const [name, setName] = useState(profile.name);
    const cleaned = name.trim().replace(/\s+/g, " ");
    const dirty = cleaned !== profile.name;
    const save = (event: FormEvent) => {
        event.preventDefault();
        rename.mutate(cleaned, {
            onSuccess: (saved) => {
                setName(saved.name);
                toast({ title: "Name saved", description: saved.name, tone: "success" });
            },
        });
    };
    return (
        <SettingsSection
            icon={IconUser}
            anchor={ABOUT_YOU.anchor}
            title={ABOUT_YOU.title}
            description="Your name, email, role and how you sign in."
            actions={
                <Button
                    type="submit"
                    form={PROFILE_FORM}
                    variant="outline"
                    disabled={!dirty || !cleaned}
                    loading={rename.isPending}
                >
                    Save
                </Button>
            }
        >
            <form id={PROFILE_FORM} onSubmit={save} className="flex flex-col gap-4">
                <FormRows>
                    <FormRow id={NAME_INPUT} label={ABOUT_YOU.settings.name.label}>
                        <Input
                            id={NAME_INPUT}
                            value={name}
                            maxLength={200}
                            autoComplete="name"
                            readOnly={rename.isPending}
                            onChange={(event) => setName(event.target.value)}
                            className="w-full max-w-sm"
                        />
                    </FormRow>
                    <FormRow
                        label={ABOUT_YOU.settings.email.label}
                        detail={profile.provider ? `Managed by ${profile.provider}` : undefined}
                    >
                        <span className="min-w-0 truncate">{profile.email ?? "No email"}</span>
                    </FormRow>
                    <FormRow
                        label={ABOUT_YOU.settings.role.label}
                        detail={profile.role_locked ? "From your groups" : "Set by an admin"}
                    >
                        <span>{profile.role ? ROLE_LABELS[profile.role] : "No role"}</span>
                    </FormRow>
                    <FormRow label={ABOUT_YOU.settings.signInMethod.label}>
                        <span>{signInMethod(profile)}</span>
                    </FormRow>
                    {allows(profile.role, "builder") && (
                        <FormRow
                            label={ABOUT_YOU.settings.apiKeys.label}
                            detail="For the API and MCP"
                        >
                            <Link href={API_KEYS_PATH} className="text-primary hover:underline">
                                Open API keys
                            </Link>
                        </FormRow>
                    )}
                </FormRows>
                <ErrorLine error={rename.error} />
            </form>
        </SettingsSection>
    );
}

function PasswordForm({ profile }: { profile: Profile }) {
    const toast = useToast();
    const change = useChangePassword();
    const [current, setCurrent] = useState("");
    const [password, setPassword] = useState("");
    const [again, setAgain] = useState("");
    const mismatch = again.length > 0 && again !== password;
    const ready = current.length > 0 && password.length >= MIN_PASSWORD && again === password;
    const submit = (event: FormEvent) => {
        event.preventDefault();
        change.mutate(
            { current_password: current, password },
            {
                onSuccess: ({ ended }) => {
                    setCurrent("");
                    setPassword("");
                    setAgain("");
                    toast({
                        title: "Password changed",
                        description:
                            ended > 0
                                ? `Signed out ${sessionsText(ended)}.`
                                : "You stay signed in here.",
                        tone: "success",
                    });
                },
            },
        );
    };
    return (
        <SettingsSection
            icon={IconKey}
            anchor={PASSWORD.anchor}
            title={PASSWORD.title}
            description="Changing it signs you out everywhere else."
            actions={
                <Button
                    type="submit"
                    form={PASSWORD_FORM}
                    disabled={!ready}
                    loading={change.isPending}
                >
                    Change password
                </Button>
            }
        >
            <form id={PASSWORD_FORM} onSubmit={submit} className="flex flex-col gap-4">
                <input
                    type="email"
                    autoComplete="username"
                    value={profile.email ?? ""}
                    readOnly
                    hidden
                />
                <FormRows>
                    <FormRow id="current-password" label="Current password">
                        <FormControl>
                            <Input
                                id="current-password"
                                type="password"
                                autoComplete="current-password"
                                value={current}
                                onChange={(event) => setCurrent(event.target.value)}
                                required
                            />
                        </FormControl>
                    </FormRow>
                    <FormRow
                        id="new-password"
                        label="New password"
                        detail={`At least ${MIN_PASSWORD} characters`}
                    >
                        <FormControl>
                            <Input
                                id="new-password"
                                type="password"
                                autoComplete="new-password"
                                value={password}
                                minLength={MIN_PASSWORD}
                                onChange={(event) => setPassword(event.target.value)}
                                required
                            />
                        </FormControl>
                    </FormRow>
                    <FormRow id="new-password-again" label="New password again">
                        <FormControl>
                            <Input
                                id="new-password-again"
                                type="password"
                                autoComplete="new-password"
                                value={again}
                                aria-invalid={mismatch || undefined}
                                aria-describedby={mismatch ? "new-password-mismatch" : undefined}
                                onChange={(event) => setAgain(event.target.value)}
                                required
                            />
                            {mismatch && (
                                <span
                                    id="new-password-mismatch"
                                    className="text-sm text-destructive"
                                >
                                    The passwords do not match
                                </span>
                            )}
                        </FormControl>
                    </FormRow>
                </FormRows>
                <ErrorLine error={change.error} />
            </form>
        </SettingsSection>
    );
}

function PasswordSection({ profile }: { profile: Profile }) {
    if (profile.source === "local") {
        return <PasswordForm profile={profile} />;
    }
    return (
        <SettingsSection
            icon={IconKey}
            anchor={PASSWORD.anchor}
            title={PASSWORD.title}
            description="Single sign-on and proxy accounts have no password in minibrain."
        >
            <p className="text-muted-foreground">
                {`Your password is managed by ${profile.provider ?? "your identity provider"}.`}
            </p>
        </SettingsSection>
    );
}

function SessionRow({ row }: { row: SignInSession }) {
    const end = useEndSession();
    return (
        <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-panel py-3">
            <div className="flex min-w-0 flex-col gap-0.5">
                <span className="flex items-center gap-2">
                    <Tip tip={row.user_agent}>
                        <span className="truncate">{deviceName(row.user_agent)}</span>
                    </Tip>
                    {row.current && <Badge variant="info">This device</Badge>}
                </span>
                <span className="text-sm text-muted-foreground">
                    <span className="font-mono">{row.ip ?? "Unknown address"}</span>
                    {" · "}
                    <span>
                        Signed in <When value={row.created_at} />
                    </span>
                    {" · "}
                    <span>
                        Last active <When value={row.last_seen_at} />
                    </span>
                </span>
                <ErrorLine error={end.error} />
            </div>
            {!row.current && (
                <Button
                    variant="outline"
                    size="sm"
                    loading={end.isPending}
                    onClick={() => end.mutate(row.id)}
                >
                    Sign out
                </Button>
            )}
        </li>
    );
}

function SessionsSection({ profile }: { profile: Profile }) {
    const toast = useToast();
    const sessions = useMySessions();
    const endOthers = useEndOtherSessions();
    const rows = sessions.data ?? [];
    const others = rows.filter((row) => !row.current).length;
    const proxied = profile.source === "proxy";
    const signOutOthers = () =>
        endOthers.mutate(undefined, {
            onSuccess: ({ ended }) =>
                toast({
                    title: "Signed out everywhere else",
                    description: `Ended ${sessionsText(ended)}.`,
                    tone: "success",
                }),
        });
    return (
        <SettingsSection
            icon={IconDevices}
            anchor={SESSIONS.anchor}
            title={SESSIONS.title}
            description={
                proxied
                    ? "Your sign-in proxy keeps your sessions."
                    : "Browsers signed in as you. Sign out any you do not recognise."
            }
            flush={!proxied && rows.length > 0}
            actions={
                proxied ? undefined : (
                    <Button
                        variant="outline"
                        disabled={others === 0}
                        loading={endOthers.isPending}
                        onClick={signOutOthers}
                    >
                        {SESSIONS.settings.signOutOthers.label}
                    </Button>
                )
            }
        >
            {proxied ? (
                <p className="text-muted-foreground">
                    You sign in through your sign-in proxy, so minibrain keeps no sessions for you.
                    Sign out there.
                </p>
            ) : rows.length > 0 ? (
                <ul className="divide-y">
                    {rows.map((row) => (
                        <SessionRow key={row.id} row={row} />
                    ))}
                </ul>
            ) : sessions.isPending ? (
                <SkeletonRows
                    label="Loading sessions"
                    rows={2}
                    lines={2}
                    columns={["fill", "w-24"]}
                />
            ) : (
                <p className="text-muted-foreground">No sessions.</p>
            )}
            {(sessions.error || endOthers.error) && (
                <div className={rows.length > 0 ? "border-t px-panel py-3" : "pt-3"}>
                    <ErrorLine
                        error={sessions.error ?? endOthers.error}
                        onRetry={sessions.refetch}
                    />
                </div>
            )}
        </SettingsSection>
    );
}

function CategoryRow({ category }: { category: NotificationCategory }) {
    const mute = useMuteCategory();
    const id = `notify-${category.category}`;
    return (
        <SettingsRow
            id={id}
            toggle
            label={category.label}
            description={category.description}
            error={errorMessage(mute.error)}
            control={
                <Switch
                    id={id}
                    checked={!category.muted}
                    readOnly={mute.isPending}
                    onCheckedChange={(on) =>
                        mute.mutate({ category: category.category, muted: !on })
                    }
                />
            }
        />
    );
}

function NotificationGroupSection({
    group,
    categories,
}: {
    group: NotificationGroup;
    categories: NotificationCategory[];
}) {
    return (
        <SettingsSection
            icon={group.icon}
            anchor={group.section.anchor}
            title={group.section.title}
            description={group.description}
        >
            <SettingsGroup>
                {categories.map((category) => (
                    <CategoryRow key={category.category} category={category} />
                ))}
            </SettingsGroup>
        </SettingsSection>
    );
}

function inGroup(categories: NotificationCategory[], key: GroupKey): NotificationCategory[] {
    return categories
        .filter((category) => GROUP_OF[category.category] === key)
        .sort(
            (left, right) =>
                CATEGORY_ORDER.indexOf(left.category) - CATEGORY_ORDER.indexOf(right.category),
        );
}

function NotificationSections() {
    const categories = useNotificationCategories();
    const shown = categories.data ?? [];
    return (
        <AnchoredSections id={NOTIFICATIONS_ANCHOR}>
            <ErrorLine error={categories.error} onRetry={categories.refetch} />
            {(Object.keys(NOTIFICATION_GROUPS) as GroupKey[]).map((key) => {
                const rows = inGroup(shown, key);
                return rows.length > 0 ? (
                    <NotificationGroupSection
                        key={key}
                        group={NOTIFICATION_GROUPS[key]}
                        categories={rows}
                    />
                ) : null;
            })}
        </AnchoredSections>
    );
}

export function ProfilePage() {
    const profile = useProfile();
    const data = profile.data;
    return (
        <SettingsLayout
            title="Profile"
            caption="How you show up on this install, your password and the browsers signed in as you. Applies to you only."
        >
            <ErrorLine error={profile.error} onRetry={profile.refetch} />
            {data && (
                <SettingsSections>
                    <ProfileSection key={data.id} profile={data} />
                    <PasswordSection key={`${data.id}-password`} profile={data} />
                    <SessionsSection key={`${data.id}-sessions`} profile={data} />
                </SettingsSections>
            )}
        </SettingsLayout>
    );
}

export function PreferencesPage() {
    const notified = allows(usePerson()?.role, "viewer");
    return (
        <SettingsLayout
            title="Preferences"
            caption={
                notified
                    ? "How minibrain looks in this browser and what the bell tells you about. Applies to you only."
                    : "How minibrain looks in this browser."
            }
        >
            <SettingsSections>
                <SettingsSection
                    icon={IconPalette}
                    anchor={APPEARANCE.anchor}
                    title={APPEARANCE.title}
                    description="For this browser."
                >
                    <ThemeChoice />
                </SettingsSection>
                {notified && <NotificationSections />}
            </SettingsSections>
        </SettingsLayout>
    );
}
