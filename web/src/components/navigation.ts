import {
    IconActivity,
    IconAdjustmentsHorizontal,
    IconCompass,
    IconCube,
    IconCylinder,
    IconDatabase,
    IconGauge,
    IconHome,
    IconInfoCircle,
    IconKey,
    IconListCheck,
    IconPlayerPlay,
    IconPlugConnected,
    IconScale,
    IconSchool,
    IconScript,
    IconServer,
    IconShieldCheck,
    IconTable,
    IconThumbUp,
    IconUser,
    IconUsers,
} from "@tabler/icons-react";
import type { IconComponent } from "obp-ui/shell";
import type { Role } from "~/api/authQueries";
import { allows } from "~/lib/access";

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

export const ACCOUNT_PATH = "/settings/account";

export const DOCS_URL = "https://getminibrain.com/docs";

export const GITHUB_URL = "https://github.com/getminibrain/minibrain";

export const WHATS_NEW_HASH = "whats-new";

const CHANGELOG_URL = "https://getminibrain.com/docs/changelog";

export function changelogUrl(version?: string | null): string {
    return version && /^\d+\.\d+\.\d+$/.test(version)
        ? `${CHANGELOG_URL}#v${version}`
        : CHANGELOG_URL;
}

const ACCOUNT_PAGES: NavEntry[] = [{ label: "Your account", path: ACCOUNT_PATH, icon: IconUser }];

const ADMIN_PAGES: NavEntry[] = [
    { label: "General", path: "/settings", icon: IconAdjustmentsHorizontal, role: "admin" },
    { label: "Security", path: "/settings/security", icon: IconShieldCheck, role: "admin" },
    { label: "Accounts", path: "/settings/accounts", icon: IconUsers, role: "admin" },
    { label: "Audit log", path: "/settings/audit", icon: IconScript, role: "admin" },
    { label: "Data", path: "/settings/data", icon: IconTable, role: "admin" },
    { label: "Storage", path: "/settings/storage", icon: IconCylinder, role: "admin" },
    { label: "Connections", path: "/settings/connections", icon: IconPlugConnected, role: "admin" },
    {
        label: "Reference models",
        path: "/settings/reference-models",
        icon: IconScale,
        role: "admin",
    },
    { label: "This install", path: "/settings/install", icon: IconInfoCircle, role: "admin" },
];

const SETTINGS_SECTIONS: NavSection[] = [
    { label: "Settings", items: ACCOUNT_PAGES },
    { label: "Admin", items: ADMIN_PAGES },
];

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
