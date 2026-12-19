import type { Role } from "~/api/authQueries";
import {
    NOTIFICATIONS_ANCHOR,
    SETTINGS_PATHS,
    type SettingsPath,
    settingsHref,
} from "~/lib/settingsPaths";

type Words = readonly string[];

export type Setting = {
    anchor: string;
    label: string;
    description: string;
    keywords: Words;
    aliases?: Words;
    policy?: string;
    role?: Role;
};

type SettingSpec = Omit<Setting, "anchor"> & { anchor?: string };

type SectionOptions = { role?: Role; description?: string; keywords?: Words; anchor?: string };

export type SettingsSection<T extends Record<string, Setting> = Record<string, Setting>> = {
    anchor: string;
    title: string;
    role?: Role;
    description?: string;
    keywords: Words;
    settings: T;
};

export type IndexEntry = {
    key: string;
    path: SettingsPath;
    anchor: string;
    sectionAnchor: string;
    section: string;
    role?: Role;
    label: string;
    description: string;
    keywords: Words;
    aliases?: Words;
    policy?: string;
};

function slug(text: string): string {
    return text
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "");
}

function keyAnchor(key: string): string {
    return slug(key.replace(/([a-z])([A-Z])/g, "$1-$2"));
}

export function policyAnchor(name: string): string {
    return slug(name);
}

function setting(label: string, description: string, keywords: Words = []): SettingSpec {
    return { label, description, keywords };
}

const ON_SECTION = "\u0000section";

function at(anchor: string, spec: SettingSpec): SettingSpec {
    return { ...spec, anchor };
}

function onSection(spec: SettingSpec): SettingSpec {
    return at(ON_SECTION, spec);
}

function pageTop(spec: SettingSpec): SettingSpec {
    return at("", spec);
}

function aka(aliases: Words, spec: SettingSpec): SettingSpec {
    return { ...spec, aliases };
}

function only(role: Role, spec: SettingSpec): SettingSpec {
    return { ...spec, role };
}

function policy(
    name: string,
    keywords: Words = [],
    shown?: { label: string; description: string },
): SettingSpec {
    return {
        policy: name,
        anchor: policyAnchor(name),
        label: shown?.label ?? "",
        description: shown?.description ?? "",
        keywords,
    };
}

function section<T extends Record<string, SettingSpec>>(
    title: string,
    specs: T,
    options: SectionOptions = {},
): SettingsSection<{ [K in keyof T]: Setting }> {
    const own = options.anchor ?? slug(title);
    const rows = Object.entries(specs).map(([key, spec]) => spec.anchor ?? keyAnchor(key));
    const anchor = rows.includes(own) ? `${own}-section` : own;
    const settings = Object.fromEntries(
        Object.entries(specs).map(([key, spec]) => [
            key,
            {
                ...spec,
                anchor: spec.anchor === ON_SECTION ? anchor : (spec.anchor ?? keyAnchor(key)),
            },
        ]),
    ) as { [K in keyof T]: Setting };
    return {
        anchor,
        title,
        role: options.role,
        description: options.description,
        keywords: options.keywords ?? [],
        settings,
    };
}

export const PROFILE = {
    profile: section("Profile", {
        name: onSection(
            setting("Name", "Shown in the sidebar, on audit events and to admins.", [
                "display name",
                "rename",
                "full name",
                "profile",
            ]),
        ),
        email: onSection(
            setting(
                "Email",
                "The address you sign in with; set by your identity provider for SSO.",
                ["email address", "username"],
            ),
        ),
        role: onSection(
            setting("Role", "Viewer, Builder or Admin, given by an admin or your groups.", [
                "permissions",
                "access",
            ]),
        ),
        signInMethod: onSection(
            setting("Sign-in method", "Password, single sign-on or a proxy.", [
                "sso",
                "oidc",
                "proxy",
                "login",
            ]),
        ),
        apiKeys: only(
            "builder",
            onSection(
                setting("API keys", "Your keys for the API and MCP are under Operate, API keys.", [
                    "token",
                    "keys",
                    "mcp",
                    "bearer",
                ]),
            ),
        ),
    }),
    password: section("Password", {
        changePassword: onSection(
            setting(
                "Change password",
                "Needs your current password; signs you out everywhere else.",
                ["new password", "reset password", "credentials", "security"],
            ),
        ),
    }),
    sessions: section("Sessions", {
        signOutOthers: onSection(
            setting("Sign out everywhere else", "Ends every session but this one.", [
                "devices",
                "browsers",
                "logout",
                "sign out",
                "active sessions",
            ]),
        ),
    }),
};

const NOTIFICATION_WORDS = ["bell", "inbox", "mute", "alerts", "unread", "notifications"];

export const PREFERENCES = {
    appearance: section("Appearance", {
        theme: aka(
            ["dark mode", "light mode"],
            onSection(
                setting("Theme", "Light, dark, or follow your device.", [
                    "dark mode",
                    "light mode",
                    "night",
                    "colour scheme",
                    "color scheme",
                    "system",
                ]),
            ),
        ),
    }),
    notifications: section(
        "Notifications",
        {
            building: at(
                "building-notifications",
                only(
                    "builder",
                    setting(
                        "Building",
                        "Your training runs and evaluations, and answers waiting for review.",
                        [
                            "training finished",
                            "training failed",
                            "evaluation",
                            "scoring",
                            "review queue",
                            "feedback",
                        ],
                    ),
                ),
            ),
            running: at(
                "running-notifications",
                setting(
                    "Running",
                    "Your deploys, models that stop serving and API keys about to expire.",
                    ["deployed", "live", "engine", "model problems", "api keys", "expire"],
                ),
            ),
            install: at(
                "install-notifications",
                only(
                    "builder",
                    setting(
                        "The install",
                        "Platform health, your exports and downloads, and updates.",
                        [
                            "health",
                            "disk",
                            "offline",
                            "exports",
                            "downloads",
                            "updates",
                            "what's new",
                        ],
                    ),
                ),
            ),
        },
        {
            role: "viewer",
            anchor: NOTIFICATIONS_ANCHOR,
            description: "What the bell tells you about.",
            keywords: NOTIFICATION_WORDS,
        },
    ),
};

export const COMPUTE = {
    prices: section(
        "Compute prices",
        {
            currency: setting("Currency", "Labels every price. No conversion between currencies.", [
                "usd",
                "eur",
                "gbp",
                "money",
            ]),
            hourly: onSection(
                setting(
                    "Price per hour",
                    "What an hour of each pool's GPU time costs, so scores show cost per 1M tokens and training runs their cost.",
                    ["cost", "pricing", "gpu", "rate", "hourly", "pool", "budget"],
                ),
            ),
        },
        { role: "admin" },
    ),
    gpus: section(
        "GPUs",
        {
            gpuSharing: policy("gpu_sharing", [
                "gpu",
                "share",
                "sharing",
                "nvidia",
                "memory",
                "train beside",
                "same gpu",
            ]),
        },
        {
            role: "admin",
            description: "Whether engines and jobs share an NVIDIA GPU or each take a whole one.",
            keywords: ["gpu", "cuda", "engines", "jobs", "training"],
        },
    ),
    resourceAlerts: section(
        "Resource alerts",
        {
            busyPercent: policy("coordinator_busy_percent", [
                "cpu",
                "memory",
                "ram",
                "busy",
                "load",
                "threshold",
                "slow",
                "short of resources",
            ]),
            busyMinutes: policy("coordinator_busy_minutes", [
                "duration",
                "sustained",
                "minutes",
                "how long",
            ]),
            diskFree: policy("coordinator_disk_free_gb", [
                "disk",
                "free space",
                "storage",
                "full",
                "home folder",
            ]),
            apiP95: policy("coordinator_api_p95_ms", [
                "latency",
                "p95",
                "slow",
                "response time",
                "api",
            ]),
        },
        {
            role: "admin",
            description:
                "When the coordinator's machine is short of resources, admins get a notification.",
            keywords: ["notification", "alert", "bell", "inbox", "resources", "coordinator"],
        },
    ),
    pools: section("Pools and machines", {
        pools: setting("Pools", "How many compute pools there are.", ["gpu pools"]),
        machines: setting("Machines", "Machines and how many are online.", [
            "nodes",
            "servers",
            "gpus",
        ]),
        workers: setting("Workers online", "Processes that run training and evaluation jobs.", [
            "jobs",
            "training",
            "processes",
        ]),
        engines: setting("Engines online", "Model servers reporting in the last 30 seconds.", [
            "serving",
            "inference",
            "model servers",
            "sglang",
            "vllm",
        ]),
    }),
};

const TLS_WORDS = ["certificate", "ca", "tls", "pem", "trust"];

export const OBSERVABILITY = {
    otel: section("OpenTelemetry export", {
        otelProtocol: aka(
            ["otlp", "otel"],
            policy("otel_protocol", [
                "otlp",
                "otel",
                "traces",
                "metrics",
                "observability",
                "telemetry",
            ]),
        ),
        otelEndpoint: policy("otel_endpoint", ["collector", "otlp", "url"]),
        otelHeaders: policy("otel_headers", ["authorization", "bearer", "token"]),
        otelServiceName: policy("otel_service_name", ["service.name", "service"]),
        otelCaBundle: policy("otel_ca_bundle", TLS_WORDS),
    }),
    metrics: section("Metrics and logs", {
        prometheus: aka(
            ["metrics"],
            setting("Prometheus", "Metrics on /metrics for your own scraper.", [
                "metrics",
                "/metrics",
                "scrape",
                "grafana",
                "observability",
            ]),
        ),
        logFormat: setting("Log format", "Text or JSON lines on standard output.", [
            "json logs",
            "structured logging",
            "stdout",
            "observability",
        ]),
    }),
    usage: section("Usage statistics", {
        usageStatistics: aka(
            ["telemetry", "analytics"],
            policy(
                "usage_statistics",
                ["telemetry", "analytics", "tracking", "phone home", "privacy", "opt out"],
                {
                    label: "Usage statistics",
                    description:
                        "Anonymous usage counts sent to the minibrain developers once a day, and the switch that turns them off.",
                },
            ),
        ),
        whatIsSent: setting(
            "What is sent",
            "The last usage counts sent: when, where to, whether they arrived, and the payload in full.",
            ["telemetry", "getminibrain.com", "json", "payload", "last sent", "install id"],
        ),
    }),
};

export const INSTALL = {
    signInPage: section(
        "Sign-in page",
        {
            installName: policy("install_name", [
                "name",
                "label",
                "environment",
                "production",
                "staging",
                "tenant",
                "sign-in page",
                "login page",
                "tab title",
                "branding",
            ]),
        },
        { role: "admin" },
    ),
    diagnostics: section("Diagnostics", {
        download: pageTop(
            setting(
                "Download diagnostics",
                "A zip of versions, settings, policies and recent warnings for a support request, without secrets.",
                ["support", "debug", "bundle", "logs", "zip"],
            ),
        ),
    }),
    software: section("Software", {
        minibrain: setting("minibrain", "The version of minibrain running here.", [
            "version",
            "release",
            "upgrade",
        ]),
        build: setting("Build", "The commit this install was built from.", [
            "commit",
            "git",
            "sha",
        ]),
        python: setting("Python", "The Python version.", ["version"]),
        duckdb: setting("DuckDB", "The DuckDB version that reads data sources.", ["version"]),
        pytorch: setting("PyTorch", "The PyTorch version used for training.", [
            "torch",
            "cuda",
            "version",
        ]),
        transformers: setting("Transformers", "The Hugging Face Transformers version.", [
            "hugging face",
            "version",
        ]),
        presidio: setting("Presidio", "The Presidio version that finds personal data.", [
            "pii",
            "version",
        ]),
        spacy: setting("spaCy", "The spaCy version Presidio runs its names model on.", [
            "pii",
            "nlp",
            "version",
        ]),
        namesModel: setting(
            "Names model",
            "The spaCy model Presidio finds names and places with; downloaded under Settings, Data.",
            ["pii", "presidio", "en_core_web_lg", "en_core_web_sm", "names", "places"],
        ),
        os: setting("Operating system", "The server's operating system.", [
            "os",
            "linux",
            "macos",
            "platform",
        ]),
        arch: setting("Architecture", "The server's CPU architecture.", [
            "cpu",
            "arm64",
            "x86_64",
            "aarch64",
        ]),
    }),
    locations: section("Locations", {
        server: setting("Server", "The pool and host name of the coordinator's machine.", [
            "hostname",
            "host",
            "machine",
            "pool",
        ]),
        home: setting("Home folder", "Settings, secrets, the database and model files.", [
            "minibrain_home",
            "data directory",
            "install path",
            "path",
        ]),
        database: setting("Database", "The SQLite file or PostgreSQL address.", [
            "sqlite",
            "postgresql",
            "postgres",
            "db",
            "database path",
        ]),
        artifactStorage: setting(
            "Artifact storage",
            "The local folder or S3-compatible bucket artifacts are stored in.",
            ["s3", "bucket", "storage path"],
        ),
        storageEndpoint: setting("Storage endpoint", "The S3-compatible store's address.", [
            "s3",
            "url",
        ]),
        web: setting("Web UI", "Where the web interface is served from.", [
            "frontend",
            "static files",
            "build",
        ]),
    }),
};

export const ACCOUNTS = {
    people: section(
        "People",
        {
            invite: pageTop(
                setting(
                    "Invite person",
                    "Adds someone who signs in with a password; they get a one-time link to set it.",
                    ["add user", "new user", "create account", "password link", "onboard"],
                ),
            ),
        },
        {
            description: "Everyone who can sign in, with their role and status.",
            keywords: [
                "users",
                "members",
                "accounts",
                "roles",
                "disable",
                "turn off",
                "deactivate",
                "reset password",
            ],
        },
    ),
};

export const SIGN_IN = {
    sources: section("Sign-in sources", {
        passwords: setting(
            "Passwords",
            "People an admin invites under Accounts sign in with a password they choose.",
            ["local accounts", "password"],
        ),
        sso: aka(
            ["sso", "oidc"],
            setting(
                "Single sign-on",
                "OpenID Connect with Entra, Okta, ADFS or Keycloak, set by auth.oidc in minibrain.yaml.",
                ["sso", "oidc", "openid", "entra", "azure ad", "okta", "keycloak", "idp"],
            ),
        ),
        proxy: aka(
            ["header auth"],
            setting(
                "Reverse proxy",
                "Signs people in from the user, email and groups headers of a trusted proxy.",
                ["header auth", "identity headers", "oauth2-proxy", "forward auth"],
            ),
        ),
        groups: onSection(
            setting(
                "Group to role mapping",
                "Identity provider groups mapped to roles by auth.roles in minibrain.yaml.",
                ["groups", "rbac", "auth.roles", "ldap", "ad groups", "sso"],
            ),
        ),
    }),
    rolesAndSessions: section("Roles and sessions", {
        defaultRole: policy("default_role", [
            "sso",
            "single sign-on",
            "oidc",
            "proxy",
            "new users",
            "groups",
        ]),
        sessionIdle: aka(
            ["idle timeout", "session timeout"],
            policy("session_idle_minutes", [
                "timeout",
                "idle",
                "inactivity",
                "sign out",
                "logout",
                "session",
            ]),
        ),
        sessionHours: policy("session_hours", [
            "session",
            "lifetime",
            "expiry",
            "sign in again",
            "logout",
        ]),
    }),
    apiKeys: section("API keys", {
        keyExpiry: aka(
            ["token expiry"],
            policy("key_expiry_days", ["api keys", "tokens", "expire", "rotation"]),
        ),
    }),
};

export const MODELS = {
    downloads: section("Downloads and imports", {
        modelSources: policy("model_sources", [
            "publishers",
            "hugging face",
            "huggingface",
            "hub",
            "downloads",
            "imports",
        ]),
        licenceMode: policy("licence_mode", ["license", "commercial", "non-commercial", "terms"], {
            label: "Allow any licence",
            description: "Only the licences ticked below, each reviewed for commercial use.",
        }),
        licences: at(
            policyAnchor("licence_mode"),
            policy("licences", ["license", "apache", "mit", "llama", "commercial"]),
        ),
        safetensorsOnly: policy("safetensors_only", [
            "pickle",
            "weights",
            "code execution",
            "malware",
        ]),
    }),
    catalogue: section(
        "Model catalogue",
        {
            catalogueUpdates: setting(
                "Catalogue updates",
                "Check the model catalogue for newer entries now.",
                ["sync", "refresh", "update", "getminibrain.com", "catalog"],
            ),
            dailySync: setting("Check every day", "Looks for a newer catalogue once a day.", [
                "schedule",
                "automatic",
                "sync",
                "daily",
                "cron",
            ]),
        },
        { role: "admin" },
    ),
    judge: section(
        "Judge model",
        {
            judgeModel: setting("Judge model", "For every model that does not pick its own.", [
                "judge",
                "rubric",
                "grader",
                "evaluation",
                "llm as a judge",
                "scoring",
                "chat assistant",
            ]),
        },
        { role: "admin" },
    ),
};

export const REFERENCE_MODELS = {
    policy: section("Policy", {
        referenceModels: policy("reference_models", [
            "openai",
            "anthropic",
            "google",
            "gemini",
            "gpt",
            "claude",
            "bedrock",
            "aws",
            "api",
            "compare",
            "baseline",
            "egress",
        ]),
    }),
    models: section(
        "Reference models",
        {
            add: only(
                "admin",
                onSection(
                    setting(
                        "Add reference model",
                        "Adds a provider's model with its write-only key and its list price per 1M tokens.",
                        [
                            "new reference model",
                            "api key",
                            "access key",
                            "price",
                            "openai",
                            "anthropic",
                            "google",
                            "bedrock",
                            "aws",
                            "vpc endpoint",
                        ],
                    ),
                ),
            ),
        },
        {
            anchor: "models",
            description:
                "GPT, Claude, Gemini, Claude on Amazon Bedrock or any OpenAI-compatible model that your own models are scored against on the same held-out rows.",
            keywords: [
                "openai",
                "anthropic",
                "google",
                "gemini",
                "gpt",
                "claude",
                "bedrock",
                "aws",
                "compare",
                "benchmark",
                "list price",
                "api key",
                "baseline",
            ],
        },
    ),
    routes: section(
        "Upstream routes",
        {
            add: only(
                "admin",
                onSection(
                    setting(
                        "Add route",
                        "Gives a reference model an API name, so apps call it through minibrain and their calls are logged.",
                        ["new route", "forward", "proxy", "distillation", "model name"],
                    ),
                ),
            ),
        },
        {
            description:
                "API names that forward apps' OpenAI-style calls to a reference model and log them, so they can become training data.",
            keywords: [
                "upstream",
                "route",
                "forward",
                "proxy",
                "distillation",
                "teacher",
                "gateway",
            ],
        },
    ),
};

export const CONNECTIONS = {
    connections: section(
        "Buckets and databases",
        {
            add: only(
                "admin",
                onSection(
                    setting(
                        "Add connection",
                        "Adds a bucket or database with its endpoint and a write-only secret.",
                        ["new connection", "s3", "postgres", "mysql", "credentials"],
                    ),
                ),
            ),
        },
        {
            description:
                "S3-compatible buckets, PostgreSQL and MySQL databases that data sources and model imports read from.",
            keywords: [
                "s3",
                "postgres",
                "postgresql",
                "mysql",
                "minio",
                "database",
                "bucket",
                "credentials",
                "connection string",
            ],
        },
    ),
    extensions: section(
        "DuckDB extensions",
        {},
        {
            description:
                "Extensions that S3, database, Iceberg and Delta Lake sources read through, installed from a folder or a mirror.",
            keywords: [
                "httpfs",
                "iceberg",
                "delta",
                "postgres_scanner",
                "mysql_scanner",
                "offline",
                "air-gapped",
            ],
        },
    ),
};

export const DATA = {
    personalData: section("Personal data", {
        namesModel: aka(
            ["pii", "presidio", "spacy"],
            setting(
                "Names model",
                "The spaCy model Presidio finds names and places with. Without one, names and places are not scrubbed.",
                [
                    "names",
                    "places",
                    "en_core_web_lg",
                    "en_core_web_sm",
                    "download",
                    "gdpr",
                    "privacy",
                ],
            ),
        ),
    }),
    uploadSize: section("Upload size", {
        uploadGib: aka(
            ["upload limit"],
            setting(
                "Largest upload, in GiB",
                "A source file larger than this is refused while it uploads.",
                ["upload size", "max upload", "file size", "size limit", "cap"],
            ),
        ),
    }),
    versionSize: section("Version size", {
        rowLimit: aka(
            ["row limit"],
            setting(
                "Most rows in one version",
                "A dataset version copies at most this many of its query's rows; a larger result is refused.",
                ["row limit", "max rows", "maximum rows", "size limit", "cap"],
            ),
        ),
    }),
    versionRetention: section("Version retention", {
        keepVersions: aka(
            ["dataset version retention"],
            setting(
                "Keep the last unused versions per dataset",
                "Older ones are removed with their files.",
                ["retention", "versions", "cleanup", "delete", "prune"],
            ),
        ),
    }),
    checks: section("Version checks", {
        duplicates: setting("Repeated inputs", "Rows whose input repeats an earlier one.", [
            "duplicates",
            "dedupe",
        ]),
        conflicts: setting("Conflicting labels", "The same input with different labels.", [
            "conflicts",
            "inconsistent",
        ]),
        balance: setting(
            "Label balance",
            "One label holding most rows, or labels with very few rows.",
            ["imbalance", "skew", "class balance"],
        ),
        leakage: setting(
            "Train and test overlap",
            "Test or held-out inputs that also appear in training.",
            ["leakage", "contamination"],
        ),
        length: setting(
            "Empty or long inputs",
            "Inputs left empty, or longer than a training example holds (estimated).",
            ["tokens", "truncation", "context length"],
        ),
        personalData: aka(
            ["pii"],
            setting(
                "Personal data",
                "Emails, phone numbers, card numbers, IBANs and your own patterns; names and places too with a names model. Detection reduces risk and is not a guarantee.",
                ["pii", "gdpr", "privacy", "email", "phone", "presidio", "names"],
            ),
        ),
        nearDuplicates: setting(
            "Near-duplicate inputs",
            "Inputs 90% alike or more to an earlier one, once case and punctuation are ignored.",
            ["near duplicates", "minhash", "dedupe", "similar"],
        ),
        majorityShare: setting("Warn when one label holds more than", "Default 90%.", [
            "majority",
            "imbalance",
            "threshold",
        ]),
        minLabelRows: setting("Warn when a label has fewer rows than", "Default 10.", [
            "minimum rows",
            "rare labels",
            "threshold",
        ]),
    }),
    folders: section("Server folders", {
        dataFolders: policy("data_folders", [
            "folders",
            "paths",
            "directories",
            "file system",
            "delta lake",
            "mounts",
        ]),
    }),
};

const S3_WORDS = ["s3", "minio", "ceph", "object storage"];

export const STORAGE = {
    location: section("Where artifacts live", {
        kind: onSection(
            setting(
                "Storage location",
                "A local folder on this server, or an S3-compatible bucket, for uploads, dataset versions, adapters, logs and base model files.",
                [...S3_WORDS, "bucket", "disk", "artifacts", "files", "weights"],
            ),
        ),
        endpoint: setting("Endpoint", "minibrain connects to this address only.", [
            ...S3_WORDS,
            "url",
        ]),
        bucket: setting("Bucket", "The bucket new artifacts go to.", S3_WORDS),
        prefix: setting("Prefix", "A folder inside the bucket.", [...S3_WORDS, "path"]),
        region: setting("Region", "Leave empty unless the store asks for one.", [
            ...S3_WORDS,
            "aws",
        ]),
        accessKey: setting("Access key", "The key ID minibrain signs requests with.", [
            ...S3_WORDS,
            "access key id",
            "credentials",
        ]),
        secret: setting("Secret key", "Kept on this server and never shown again.", [
            ...S3_WORDS,
            "secret access key",
            "password",
            "credentials",
        ]),
    }),
    models: section("Base model files", {
        place: onSection(
            setting(
                "Where base model files live",
                "Bases downloaded, imported or repaired follow Storage; bases already on the coordinator's disk stay there.",
                [...S3_WORDS, "weights", "working copy"],
            ),
        ),
    }),
    jobLogs: section("Job logs", {
        days: aka(
            ["job log retention"],
            setting(
                "Keep job logs for",
                "Logs and checkpoints of finished jobs go after this many days; 0 keeps them.",
                ["retention", "logs", "checkpoints", "cleanup", "delete", "prune", "disk"],
            ),
        ),
    }),
};

export const NETWORK = {
    network: section("Network", {
        network: policy("network", [
            "egress",
            "outbound",
            "internet",
            "offline",
            "air-gapped",
            "air gap",
            "firewall",
        ]),
        allowedHosts: policy("allowed_hosts", [
            "allowlist",
            "whitelist",
            "domains",
            "mirror",
            "egress",
        ]),
        engineTls: policy("engine_tls", [
            "tls",
            "https",
            "encryption in transit",
            "certificate",
            "ca",
            "engines",
            "gpu",
            "service mesh",
            "mtls",
        ]),
        engineCa: setting(
            "Engine CA",
            "The SHA-256 fingerprint of the CA that signs engine certificates, and when it expires.",
            ["certificate authority", "fingerprint", "ca", "tls", "engines", "expiry"],
        ),
    }),
    gateways: section("Gateways", {
        gatewayStaleHours: policy("gateway_stale_hours", [
            "stale",
            "offline gateway",
            "coordinator down",
            "saved configuration",
            "revoked keys",
        ]),
        streamMinutes: policy("stream_minutes", [
            "timeout",
            "long answers",
            "slow clients",
            "streaming",
            "deadline",
        ]),
        loadHoldMinutes: policy("load_hold_minutes", [
            "on demand",
            "load",
            "cold start",
            "hold",
            "unloaded",
            "503",
            "retry-after",
        ]),
    }),
    destinations: section("Destinations", {
        list: onSection(
            setting(
                "Destinations",
                "Each host a feature reaches, and whether the network policy allows it.",
                [
                    "endpoints",
                    "hosts",
                    "allowed",
                    "blocked",
                    "egress",
                    "outbound",
                    "getminibrain.com",
                    "hugging face",
                ],
            ),
        ),
    }),
};

export const ENCRYPTION = {
    encryption: section("Encryption at rest", {
        encryption: aka(
            ["kms", "hsm", "vault"],
            policy("encryption", [
                "master key",
                "kms",
                "hsm",
                "vault",
                "envelope",
                "key management",
                "byok",
                "cmk",
            ]),
        ),
        vaultAddress: policy("vault_address", ["hashicorp", "vault", "transit", "url"]),
        vaultMount: policy("vault_mount", ["vault", "transit", "mount path"]),
        vaultKey: policy("vault_key", ["vault", "transit key", "aes256-gcm96"]),
        vaultNamespace: policy("vault_namespace", ["vault enterprise"]),
        vaultAuth: policy("vault_auth", ["vault", "token", "approle", "authentication"]),
        vaultRoleId: policy("vault_role_id", ["approle", "vault"]),
        vaultAuthMount: policy("vault_auth_mount", ["approle", "vault"]),
        vaultCaBundle: policy("vault_ca_bundle", [...TLS_WORDS, "vault"]),
        hsmLibrary: policy("hsm_library", ["pkcs#11", "pkcs11", "softhsm", "module", "luna"]),
        hsmToken: policy("hsm_token", ["hsm", "slot", "partition"]),
        hsmKey: policy("hsm_key", ["hsm", "aes-256"]),
        kmsKey: policy("kms_key", ["aws", "kms", "arn", "cmk", "customer managed key"]),
        kmsRegion: policy("kms_region", ["aws", "kms"]),
        kmsEndpoint: policy("kms_endpoint", ["vpc endpoint", "privatelink", "aws"]),
        kmsFips: policy("kms_fips", ["fips 140", "compliance", "fedramp", "govcloud", "kms"]),
        rotate: onSection(
            setting(
                "Rotate master key",
                "Makes a new master key version and re-wraps every file's data key under it.",
                ["rotation", "rekey", "re-wrap"],
            ),
        ),
        encryptExisting: onSection(
            setting("Encrypt existing files", "Encrypts files written before encryption was on.", [
                "backfill",
                "migrate",
                "unencrypted",
            ]),
        ),
        checkFiles: onSection(
            setting(
                "Check every file",
                "Counts files under the current key, older keys or none, and finds unreadable ones.",
                ["verify", "scan", "integrity"],
            ),
        ),
    }),
};

export const AUDIT = {
    events: section("Audit events", {
        exportLog: pageTop(
            setting("Export audit log", "Downloads the filtered events as CSV or JSONL.", [
                "csv",
                "jsonl",
                "download",
                "compliance",
                "evidence",
            ]),
        ),
    }),
    auditExport: section("Audit log export", {
        siemProtocol: aka(
            ["syslog"],
            policy("siem_protocol", [
                "syslog",
                "splunk",
                "sentinel",
                "qradar",
                "audit export",
                "rfc 5424",
                "tls",
            ]),
        ),
        siemHost: policy("siem_host", ["syslog", "siem", "host"]),
        siemPort: policy("siem_port", ["syslog", "6514", "514"]),
        siemCaBundle: policy("siem_ca_bundle", TLS_WORDS),
    }),
    auditIntegrity: section("Audit integrity", {
        hashChain: setting(
            "Hash chain",
            "Every event carries a SHA-256 hash of its fields and of the event before it.",
            ["tamper", "verify", "sha-256", "immutable", "worm", "audit log"],
        ),
        breaks: setting(
            "Breaks",
            "Every chain break found, kept until an admin acknowledges it with a note.",
            ["tamper", "acknowledge", "break", "integrity"],
        ),
        siemStatus: setting("SIEM status", "Whether your SIEM is keeping up with sealed events.", [
            "syslog",
            "forwarding",
            "splunk",
        ]),
    }),
    auditRetention: section("Audit retention", {
        keep: policy("audit_retention_days", ["retention", "delete", "purge", "compliance"], {
            label: "Keep audit events",
            description: "Events older than this are deleted for good, checked every hour.",
        }),
    }),
};

export const REQUEST_LOGS = {
    requestLogs: section("Request logs", {
        requestBodies: policy("request_bodies", [
            "prompts",
            "answers",
            "payloads",
            "bodies",
            "outputs",
            "logging",
            "privacy",
            "pii",
        ]),
        requestBodiesLocked: policy("request_bodies_locked", ["lock", "per model", "enforce"]),
        logRetention: policy("log_retention_days", [
            "retention",
            "delete",
            "logs",
            "purge",
            "keep",
            "playground",
            "chats",
            "history",
        ]),
    }),
};

const PAGES: [SettingsPath, Record<string, SettingsSection>][] = [
    [SETTINGS_PATHS.profile, PROFILE],
    [SETTINGS_PATHS.preferences, PREFERENCES],
    [SETTINGS_PATHS.accounts, ACCOUNTS],
    [SETTINGS_PATHS.signIn, SIGN_IN],
    [SETTINGS_PATHS.connections, CONNECTIONS],
    [SETTINGS_PATHS.data, DATA],
    [SETTINGS_PATHS.models, MODELS],
    [SETTINGS_PATHS.referenceModels, REFERENCE_MODELS],
    [SETTINGS_PATHS.compute, COMPUTE],
    [SETTINGS_PATHS.storage, STORAGE],
    [SETTINGS_PATHS.observability, OBSERVABILITY],
    [SETTINGS_PATHS.install, INSTALL],
    [SETTINGS_PATHS.network, NETWORK],
    [SETTINGS_PATHS.encryption, ENCRYPTION],
    [SETTINGS_PATHS.audit, AUDIT],
    [SETTINGS_PATHS.requestLogs, REQUEST_LOGS],
];

function sectionEntries(path: SettingsPath, name: string, part: SettingsSection): IndexEntry[] {
    const shared = { path, sectionAnchor: part.anchor, section: part.title, role: part.role };
    const own: IndexEntry[] = part.description
        ? [
              {
                  ...shared,
                  key: `${path}:${name}`,
                  anchor: part.anchor,
                  section: "",
                  label: part.title,
                  description: part.description,
                  keywords: part.keywords,
              },
          ]
        : [];
    const rows = Object.entries(part.settings).map(([key, item]) => ({
        ...shared,
        ...item,
        key: `${path}:${name}.${key}`,
        keywords: [...item.keywords, ...part.keywords],
    }));
    return [...own, ...rows];
}

export const SETTINGS_INDEX: IndexEntry[] = PAGES.flatMap(([path, sections]) =>
    Object.entries(sections).flatMap(([name, part]) => sectionEntries(path, name, part)),
);

export function entryAt(path: string, anchor: string): IndexEntry | undefined {
    return SETTINGS_INDEX.find((entry) => entry.path === path && entry.anchor === anchor);
}

export function policyHref(name: string): string {
    const entry = SETTINGS_INDEX.find((item) => item.policy === name);
    return entry ? `${entry.path}#${entry.anchor}` : SETTINGS_PATHS.compute;
}

const SECURITY_PAGES: SettingsPath[] = [
    SETTINGS_PATHS.network,
    SETTINGS_PATHS.referenceModels,
    SETTINGS_PATHS.models,
    SETTINGS_PATHS.data,
    SETTINGS_PATHS.signIn,
    SETTINGS_PATHS.compute,
    SETTINGS_PATHS.install,
    SETTINGS_PATHS.requestLogs,
    SETTINGS_PATHS.audit,
    SETTINGS_PATHS.observability,
    SETTINGS_PATHS.encryption,
];

const RENAMED_SECURITY_ANCHORS: Record<string, string> = {
    "reference-models-section": REFERENCE_MODELS.policy.anchor,
    models: MODELS.downloads.anchor,
    data: DATA.folders.anchor,
    "sign-in": SIGN_IN.rolesAndSessions.anchor,
    "request-logs-and-api-keys": REQUEST_LOGS.requestLogs.anchor,
};

const ACCOUNT_PAGES: SettingsPath[] = [SETTINGS_PATHS.profile, SETTINGS_PATHS.preferences];

const GENERAL_PAGES: SettingsPath[] = [SETTINGS_PATHS.compute, SETTINGS_PATHS.install];

function movedTo(pages: SettingsPath[], anchor: string, fallback: SettingsPath): string {
    const entry = SETTINGS_INDEX.find(
        (item) =>
            anchor !== "" &&
            pages.includes(item.path) &&
            (item.anchor === anchor || item.sectionAnchor === anchor),
    );
    return entry ? `${entry.path}#${anchor}` : fallback;
}

export function movedFromSecurity(anchor: string): string {
    return movedTo(
        SECURITY_PAGES,
        RENAMED_SECURITY_ANCHORS[anchor] ?? anchor,
        SETTINGS_PATHS.network,
    );
}

export function movedFromAccount(
    anchor: string,
    fallback: SettingsPath = SETTINGS_PATHS.profile,
): string {
    return anchor === NOTIFICATIONS_ANCHOR
        ? settingsHref(SETTINGS_PATHS.preferences, NOTIFICATIONS_ANCHOR)
        : movedTo(ACCOUNT_PAGES, anchor, fallback);
}

export function movedFromGeneral(anchor: string): string {
    return movedTo(GENERAL_PAGES, anchor, SETTINGS_PATHS.compute);
}
