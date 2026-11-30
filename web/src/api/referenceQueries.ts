import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type ReferenceModelInfo = Schemas["ReferenceModelInfo"];
export type ReferenceModelBody = Schemas["ReferenceModelBody"];
export type ReferenceModels = Schemas["ReferenceModels"];
export type ReferenceProvider = ReferenceModelBody["provider"];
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
    openai_compatible: "OpenAI-compatible",
};

export const DEFAULT_URLS: Record<ReferenceProvider, string> = {
    openai: "https://api.openai.com/v1",
    anthropic: "https://api.anthropic.com/v1",
    google: "https://generativelanguage.googleapis.com/v1beta",
    openai_compatible: "",
};

export const MODEL_EXAMPLES: Record<ReferenceProvider, string> = {
    openai: "gpt-5-mini",
    anthropic: "claude-sonnet-5-5",
    google: "gemini-2.5-flash",
    openai_compatible: "llama-3.3-70b-instruct",
};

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
