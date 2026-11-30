import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type RebaseInfo = Schemas["RebaseInfo"];
export type RebaseDetail = Schemas["RebaseDetail"];
export type RebaseModelInfo = Schemas["RebaseModelInfo"];
export type RebaseSide = Schemas["RebaseSide"];
export type RebasePlan = Schemas["RebasePlan"];
export type RebasePlanModel = Schemas["RebasePlanModel"];
export type RebaseState = RebaseModelInfo["state"];

const LIVE_MS = 3000;

export const REBASES_PATH = "/rebases";

export const rebaseKeys = {
    all: ["rebases"] as const,
    list: (base: string | null) => ["rebases", "list", base ?? ""] as const,
    one: (id: number) => ["rebases", "one", id] as const,
    plan: (base: string, models: string[]) => ["rebases", "plan", base, ...models] as const,
};

export function rebaseHref(id: number): string {
    return `${REBASES_PATH}/${id}`;
}

export function useRebases(base: string | null = null) {
    return useQuery({
        queryKey: rebaseKeys.list(base),
        queryFn: () =>
            unwrap(api.GET("/api/rebases", { params: { query: { base: base ?? undefined } } })),
        refetchInterval: (query) =>
            query.state.data?.some((rebase) => rebase.counts.rebuilding > 0) ? LIVE_MS : false,
    });
}

export function useRebase(id: number) {
    return useQuery({
        queryKey: rebaseKeys.one(id),
        queryFn: () =>
            unwrap(api.GET("/api/rebases/{rebase_id}", { params: { path: { rebase_id: id } } })),
        refetchInterval: (query) =>
            (query.state.data?.counts.rebuilding ?? 0) > 0 ? LIVE_MS : false,
    });
}

export function useRebasePlan(base: string, models: string[], enabled: boolean) {
    return useQuery({
        queryKey: rebaseKeys.plan(base, models),
        queryFn: () =>
            unwrap(
                api.GET("/api/rebases/plan", {
                    params: { query: { base, model: models.length > 0 ? models : undefined } },
                }),
            ),
        enabled: enabled && base !== "",
    });
}

export function startRebase(base: string, models: string[]) {
    return unwrap(api.POST("/api/rebases", { body: { base_model: base, models } }));
}

export function cancelRebase(id: number, models: string[] | null) {
    return unwrap(
        api.POST("/api/rebases/{rebase_id}/cancel", {
            params: { path: { rebase_id: id } },
            body: { models },
        }),
    );
}
