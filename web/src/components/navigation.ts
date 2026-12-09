import {
    IconActivity,
    IconAdjustmentsHorizontal,
    IconBell,
    IconCompass,
    IconCube,
    IconCylinder,
    IconDatabase,
    IconDevices,
    IconFileText,
    IconGauge,
    IconHome,
    IconInfoCircle,
    IconKey,
    IconListCheck,
    IconLock,
    IconLogin,
    IconPalette,
    IconPlayerPlay,
    IconPlugConnected,
    IconRadar,
    IconScale,
    IconSchool,
    IconScript,
    IconServer,
    IconTable,
    IconThumbUp,
    IconUser,
    IconUsers,
    IconWorld,
} from "@tabler/icons-react";
import type { IconComponent } from "obp-ui/shell";
import type { Role } from "~/api/authQueries";
import { allows } from "~/lib/access";
import { OLD_ACCOUNT_PATH, SETTINGS_PATHS } from "~/lib/settingsPaths";

type NavEntry = {
    label: string;
    path: string;
    icon: IconComponent;
    role?: Role;
    also?: string[];
};

type NavSection = { label: string | null; items: NavEntry[] };

const SECTIONS: NavSection[] = [
    { label: null, items: [{ label: "Home", path: "/", icon: IconHome }] },
    {
        label: "Explore",
        items: [
            { label: "Models", path: "/models", icon: IconCube, also: ["/rebases"] },
            { label: "Discover", path: "/discover", icon: IconCompass, role: "builder" },
            { label: "Playground", path: "/playground", icon: IconPlayerPlay },
        ],
    },
    {
        label: "Create",
        items: [
            { label: "Data", path: "/data", icon: IconDatabase, role: "builder" },
            { label: "Training", path: "/training", icon: IconSchool, role: "builder" },
            { label: "Evaluations", path: "/evaluations", icon: IconGauge, role: "builder" },
            { label: "Feedback", path: "/feedback", icon: IconThumbUp, role: "builder" },
        ],
    },
    {
        label: "Operate",
        items: [
            { label: "Monitoring", path: "/monitor", icon: IconActivity },
            { label: "Jobs", path: "/jobs", icon: IconListCheck, role: "builder" },
            { label: "Infrastructure", path: "/infrastructure", icon: IconServer, role: "admin" },
            { label: "API keys", path: "/api-keys", icon: IconKey, role: "builder" },
        ],
    },
];

export const ACCOUNT_PATH = SETTINGS_PATHS.profile;

export const DOCS_URL = "https://getminibrain.com/docs";

export const GITHUB_URL = "https://github.com/getminibrain/minibrain";

export const WHATS_NEW_HASH = "whats-new";

const CHANGELOG_URL = "https://getminibrain.com/docs/changelog";

export function changelogUrl(version?: string | null): string {
    return version && /^\d+\.\d+\.\d+$/.test(version)
        ? `${CHANGELOG_URL}#v${version}`
        : CHANGELOG_URL;
}

const ACCOUNT_PAGES: NavEntry[] = [
    { label: "Profile", path: SETTINGS_PATHS.profile, icon: IconUser },
    { label: "Password and sessions", path: SETTINGS_PATHS.sessions, icon: IconDevices },
    {
        label: "Notifications",
        path: SETTINGS_PATHS.notifications,
        icon: IconBell,
        role: "viewer",
    },
    { label: "Appearance", path: SETTINGS_PATHS.appearance, icon: IconPalette },
];

const INSTALL_PAGES: NavEntry[] = [
    {
        label: "General",
        path: SETTINGS_PATHS.general,
        icon: IconAdjustmentsHorizontal,
        role: "admin",
    },
    { label: "Observability", path: SETTINGS_PATHS.observability, icon: IconRadar, role: "admin" },
    { label: "This install", path: SETTINGS_PATHS.install, icon: IconInfoCircle, role: "admin" },
];

const ACCESS_PAGES: NavEntry[] = [
    { label: "Accounts", path: SETTINGS_PATHS.accounts, icon: IconUsers, role: "admin" },
    { label: "Sign-in", path: SETTINGS_PATHS.signIn, icon: IconLogin, role: "admin" },
];

const MODELS_AND_DATA_PAGES: NavEntry[] = [
    { label: "Models", path: SETTINGS_PATHS.models, icon: IconCube, role: "admin" },
    {
        label: "Reference models",
        path: SETTINGS_PATHS.referenceModels,
        icon: IconScale,
        role: "builder",
    },
    {
        label: "Connections",
        path: SETTINGS_PATHS.connections,
        icon: IconPlugConnected,
        role: "builder",
    },
    { label: "Data", path: SETTINGS_PATHS.data, icon: IconTable, role: "admin" },
    { label: "Storage", path: SETTINGS_PATHS.storage, icon: IconCylinder, role: "admin" },
];

const SECURITY_PAGES: NavEntry[] = [
    { label: "Network", path: SETTINGS_PATHS.network, icon: IconWorld, role: "admin" },
    { label: "Encryption", path: SETTINGS_PATHS.encryption, icon: IconLock, role: "admin" },
    { label: "Audit log", path: SETTINGS_PATHS.audit, icon: IconScript, role: "admin" },
    { label: "Request logs", path: SETTINGS_PATHS.requestLogs, icon: IconFileText, role: "admin" },
];

const SETTINGS_SECTIONS: NavSection[] = [
    { label: "Your account", items: ACCOUNT_PAGES },
    { label: "Install", items: INSTALL_PAGES },
    { label: "Access", items: ACCESS_PAGES },
    { label: "Models and data", items: MODELS_AND_DATA_PAGES },
    { label: "Security", items: SECURITY_PAGES },
];

const NO_ROLE_PATHS: string[] = [
    OLD_ACCOUNT_PATH,
    ...ACCOUNT_PAGES.filter((entry) => !entry.role).map((entry) => entry.path),
];

export function openWithoutRole(pathname: string): boolean {
    return NO_ROLE_PATHS.includes(pathname);
}

export const SETTINGS_PAGES: NavEntry[] = SETTINGS_SECTIONS.flatMap((section) => section.items);

export function visibleTo(role: Role | null | undefined): (entry: NavEntry) => boolean {
    return (entry) => !entry.role || allows(role, entry.role);
}

function shownSections(sections: NavSection[], role: Role | null | undefined): NavSection[] {
    const shown = visibleTo(role);
    return sections
        .map((section) => ({ ...section, items: section.items.filter(shown) }))
        .filter((section) => section.items.length > 0);
}

export function sectionsFor(role: Role | null | undefined): NavSection[] {
    return shownSections(SECTIONS, role);
}

export function settingsSectionsFor(role: Role | null | undefined): NavSection[] {
    return shownSections(SETTINGS_SECTIONS, role);
}

export function isSettingsPath(pathname: string): boolean {
    return pathname === "/settings" || pathname.startsWith("/settings/");
}

type NavMatch = NavEntry & { group: string | null };

const GROUPED: NavMatch[] = [
    ...SETTINGS_PAGES.map((entry) => ({ ...entry, group: "Settings" })),
    ...SECTIONS.flatMap((section) =>
        section.items.map((entry) => ({ ...entry, group: section.label })),
    ),
];

function under(pathname: string, path: string): boolean {
    return pathname === path || (path !== "/" && pathname.startsWith(`${path}/`));
}

export function isUnder(pathname: string, entry: NavEntry): boolean {
    return [entry.path, ...(entry.also ?? [])].some((path) => under(pathname, path));
}

export function navEntryFor(pathname: string): NavMatch | undefined {
    const matching = GROUPED.filter((entry) => isUnder(pathname, entry));
    return matching.sort((left, right) => right.path.length - left.path.length)[0];
}
