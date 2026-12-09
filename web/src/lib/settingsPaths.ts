export const SETTINGS_PATHS = {
    profile: "/settings/profile",
    preferences: "/settings/preferences",
    compute: "/settings/compute",
    observability: "/settings/observability",
    install: "/settings/install",
    accounts: "/settings/accounts",
    signIn: "/settings/sign-in",
    models: "/settings/models",
    referenceModels: "/settings/reference-models",
    connections: "/settings/connections",
    data: "/settings/data",
    storage: "/settings/storage",
    network: "/settings/network",
    encryption: "/settings/encryption",
    audit: "/settings/audit",
    requestLogs: "/settings/request-logs",
} as const;

export type SettingsPath = (typeof SETTINGS_PATHS)[keyof typeof SETTINGS_PATHS];

export const OLD_SETTINGS_PATHS = {
    account: "/settings/account",
    sessions: "/settings/sessions",
    notifications: "/settings/notifications",
    appearance: "/settings/appearance",
    general: "/settings",
    security: "/settings/security",
} as const;

export const NOTIFICATIONS_ANCHOR = "notifications";

export function settingsHref(path: SettingsPath, anchor?: string): string {
    return anchor ? `${path}#${anchor}` : path;
}
