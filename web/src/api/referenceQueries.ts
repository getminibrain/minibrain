import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type ReferenceModelInfo = Schemas["ReferenceModelInfo"];
export type ReferenceModelBody = Schemas["ReferenceModelBody"];
export type ReferenceModels = Schemas["ReferenceModels"];
export type ReferenceProvider = ReferenceModelBody["provider"];
export type ReferenceAuth = NonNullable<ReferenceModelBody["auth"]>;
export type ReferenceRunInfo = Schemas["ReferenceRunInfo"];
export type ReferenceRuns = Schemas["ReferenceRuns"];
export type ReferenceCost = Schemas["ReferenceCost"];
export type ReferencePlan = Schemas["ReferencePlan"];

export const referenceKeys = {
    models: ["reference-models"] as const,
    runs: (slug: string) => ["model", slug, "reference-runs"] as const,
};

export const PROVIDER_LABELS: Record<ReferenceProvider, string> = {
    openai: "OpenAI",
    anthropic: "Anthropic",
    google: "Google",
    bedrock: "Amazon Bedrock",
    openai_compatible: "OpenAI-compatible",
};

export const DEFAULT_URLS: Record<ReferenceProvider, string> = {
    openai: "https://api.openai.com/v1",
    anthropic: "https://api.anthropic.com/v1",
    google: "https://generativelanguage.googleapis.com/v1beta",
    bedrock: "",
    openai_compatible: "",
};

export const MODEL_EXAMPLES: Record<ReferenceProvider, string> = {
    openai: "gpt-5-mini",
    anthropic: "claude-sonnet-5-5",
    google: "gemini-2.5-flash",
    bedrock: "anthropic.claude-opus-5-5",
    openai_compatible: "llama-3.3-70b-instruct",
};

export const REGIONAL: ReadonlySet<ReferenceProvider> = new Set(["bedrock"]);
export const PUBLIC_APIS: ReadonlySet<ReferenceProvider> = new Set([
    "openai",
    "anthropic",
    "google",
]);

export const BEDROCK_MODELS: ReadonlyArray<{ id: string; name: string }> = [
    { id: "anthropic.claude-opus-5-5", name: "Claude Opus 5.5" },
    { id: "anthropic.claude-sonnet-5-5", name: "Claude Sonnet 5.5" },
    { id: "anthropic.claude-haiku-5-5", name: "Claude Haiku 5.5" },
    { id: "anthropic.claude-fable-5-1", name: "Claude Fable 5.1" },
    { id: "anthropic.claude-opus-4-8", name: "Claude Opus 4.8" },
    { id: "anthropic.claude-haiku-4-5", name: "Claude Haiku 4.5" },
];

export const AWS_REGIONS: ReadonlyArray<string> = [
    "us-east-1",
    "us-east-2",
    "us-west-1",
    "us-west-2",
    "ca-central-1",
    "ca-west-1",
    "sa-east-1",
    "eu-central-1",
    "eu-central-2",
    "eu-north-1",
    "eu-south-1",
    "eu-south-2",
    "eu-west-1",
    "eu-west-2",
    "eu-west-3",
    "il-central-1",
    "me-central-1",
    "af-south-1",
    "ap-northeast-1",
    "ap-northeast-2",
    "ap-northeast-3",
    "ap-south-1",
    "ap-south-2",
    "ap-southeast-1",
    "ap-southeast-2",
    "ap-southeast-3",
    "ap-southeast-4",
];

export const AUTH_LABELS: Record<ReferenceAuth, string> = {
    api_key: "Bedrock API key",
    access_key: "Access key",
};

export function defaultUrl(provider: ReferenceProvider, region: string | null | undefined): string {
    if (REGIONAL.has(provider)) {
        return region ? `https://bedrock-mantle.${region}.api.aws` : "";
    }
    return DEFAULT_URLS[provider];
}

type Destination = { provider: ReferenceProvider; inside_network: boolean };

export function insideAll(items: Destination[]): boolean {
    return items.length > 0 && items.every((item) => item.inside_network);
}

export const INSIDE_NETWORK = "Data stayed inside your network";

const RUNNING = new Set(["scoring", "judging"]);

export function isRunning(run: ReferenceRunInfo): boolean {
    return RUNNING.has(run.status);
}

export function useReferenceModels(enabled = true) {
    return useQuery({
        queryKey: referenceKeys.models,
        queryFn: () => unwrap(api.GET("/api/reference-models")),
        enabled,
    });
}

export function useReferenceRuns(slug: string) {
    return useQuery({
        queryKey: referenceKeys.runs(slug),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/reference-runs", { params: { path: { name: slug } } }),
            ),
        refetchInterval: (query) => (query.state.data?.runs.some(isRunning) ? 3000 : false),
    });
}
