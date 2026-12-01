import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import { PROBLEMS_KEY } from "./problemQueries";
import { keys } from "./queries";
import type { components } from "./schema";

export type EngineFailure = components["schemas"]["EngineFailureInfo"];
export type EngineLog = components["schemas"]["EngineLog"];
export type EngineLogLine = components["schemas"]["EngineLogLine"];

const LOG_POLL_MS = 10000;

export function useEngineLog(engineId: string, enabled: boolean) {
    return useQuery({
        queryKey: ["compute", "engine-log", engineId] as const,
        queryFn: () =>
            unwrap(
                api.GET("/api/compute/engines/{engine_id}/log", {
                    params: { path: { engine_id: engineId } },
                }),
            ),
        enabled,
        refetchInterval: LOG_POLL_MS,
    });
}

export function useRestartEngine() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (engineId: string) =>
            unwrap(
                api.POST("/api/compute/engines/{engine_id}/restart", {
                    params: { path: { engine_id: engineId } },
                }),
            ),
        onSettled: async () => {
            await client.invalidateQueries({ queryKey: ["compute", "pools"] });
            await client.invalidateQueries({ queryKey: PROBLEMS_KEY });
            await client.invalidateQueries({ queryKey: keys.models });
            await client.invalidateQueries({ queryKey: keys.allModels });
        },
    });
}
