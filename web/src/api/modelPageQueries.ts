import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { TrafficRange } from "~/lib/traffic";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type ModelActivityEvent = Schemas["ModelActivityEvent"];

const REFRESH_MS = 30_000;

export function useModelTraffic(name: string, range: TrafficRange) {
    return useQuery({
        queryKey: ["all-models", "traffic", name, range],
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/traffic", {
                    params: { path: { name }, query: { range } },
                }),
            ),
        placeholderData: keepPreviousData,
        refetchInterval: REFRESH_MS,
        enabled: name !== "",
    });
}

export function useModelActivity(name: string, limit = 40) {
    return useQuery({
        queryKey: ["all-models", "activity", name, limit],
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/activity", {
                    params: { path: { name }, query: { limit } },
                }),
            ),
        refetchInterval: REFRESH_MS,
        enabled: name !== "",
    });
}
