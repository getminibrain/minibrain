import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type UpstreamRouteInfo = Schemas["UpstreamRouteInfo"];
export type UpstreamRouteBody = Schemas["UpstreamRouteBody"];
export type UpstreamRoutes = Schemas["UpstreamRoutes"];
export type RouteCallCounts = Schemas["RouteCallCounts"];
export type LabellingInfo = Schemas["Labelling"];
export type LabellingPlan = Schemas["LabellingPlan"];
export type LabellingEstimate = Schemas["LabellingEstimate"];
export type LabellingRunInfo = Schemas["LabellingRunInfo"];

export const upstreamKeys = {
    routes: ["upstream-routes"] as const,
    calls: (id: number, since: string | null, until: string | null) =>
        ["upstream-routes", id, "calls", since, until] as const,
    labelling: (slug: string) => ["model", slug, "labelling"] as const,
    runs: ["labelling-runs"] as const,
};

export function useUpstreamRoutes(enabled = true) {
    return useQuery({
        queryKey: upstreamKeys.routes,
        queryFn: () => unwrap(api.GET("/api/upstream-routes")),
        enabled,
    });
}

export function useRouteCalls(id: number | null, since: string | null, until: string | null) {
    return useQuery({
        queryKey: upstreamKeys.calls(id ?? 0, since, until),
        queryFn: () =>
            unwrap(
                api.GET("/api/upstream-routes/{route_id}/calls", {
                    params: { path: { route_id: id ?? 0 }, query: { since, until } },
                }),
            ),
        enabled: id !== null,
    });
}

export function isLabelling(run: LabellingRunInfo): boolean {
    return run.status === "labelling";
}

export function useLabelling(slug: string | null) {
    return useQuery({
        queryKey: upstreamKeys.labelling(slug ?? ""),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/labelling", { params: { path: { name: slug ?? "" } } }),
            ),
        enabled: slug !== null,
    });
}

export function useLabellingRuns(enabled = true) {
    return useQuery({
        queryKey: upstreamKeys.runs,
        queryFn: () => unwrap(api.GET("/api/labelling-runs")),
        enabled,
        refetchInterval: (query) => (query.state.data?.some(isLabelling) ? 3000 : false),
    });
}
