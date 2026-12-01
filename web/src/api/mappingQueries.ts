import { type QueryClient, keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { Cleanup } from "~/pages/data/cleanup";
import { type ColumnMapping, compilable, complete } from "~/pages/data/mapping";
import { api, unwrap } from "./client";
import type { components } from "./schema";

export type MappingSqlInfo = components["schemas"]["MappingSqlInfo"];
export type MappingParsed = components["schemas"]["MappingParsed"];

const PARSE_PAUSE_MS = 300;

export type Compiling = { ids: number[]; mapping: ColumnMapping; cleanup: Cleanup };

function compileKey({ ids, mapping, cleanup }: Compiling) {
    return ["data", "mappings", "sql", ids, compilable(mapping), cleanup] as const;
}

function compileQuery(compiling: Compiling) {
    return {
        queryKey: compileKey(compiling),
        queryFn: () =>
            unwrap(
                api.POST("/api/data/mappings/sql", {
                    body: {
                        source_ids: compiling.ids,
                        mapping: compilable(compiling.mapping),
                        cleanup: compiling.cleanup,
                    },
                }),
            ),
        staleTime: Number.POSITIVE_INFINITY,
    };
}

export function compilesNow(compiling: Compiling): boolean {
    return compiling.ids.length > 0 && complete(compiling.mapping);
}

export function fetchCompiled(client: QueryClient, compiling: Compiling): Promise<MappingSqlInfo> {
    return client.fetchQuery(compileQuery(compiling));
}

export function useCompiled(compiling: Compiling) {
    const ready = compilesNow(compiling);
    const query = useQuery({
        ...compileQuery(compiling),
        enabled: ready,
        placeholderData: keepPreviousData,
        retry: false,
    });
    return {
        compiled: ready ? (query.data ?? null) : null,
        current: ready && !query.isPlaceholderData && query.data !== undefined,
        error: ready ? query.error : null,
    };
}

function useSettledText(text: string, pause: number): string {
    const [settled, setSettled] = useState(text);
    useEffect(() => {
        const timer = window.setTimeout(() => setSettled(text), pause);
        return () => window.clearTimeout(timer);
    }, [text, pause]);
    return settled;
}

export function useParsed(sql: string, dataset: string | null, enabled: boolean) {
    const settled = useSettledText(sql.trim(), PARSE_PAUSE_MS);
    const query = useQuery({
        queryKey: ["data", "mappings", "parse", settled, dataset] as const,
        queryFn: () =>
            unwrap(api.POST("/api/data/mappings/parse", { body: { sql: settled, dataset } })),
        enabled: enabled && settled !== "",
        placeholderData: keepPreviousData,
        staleTime: Number.POSITIVE_INFINITY,
        retry: false,
    });
    const current = settled === sql.trim() && !query.isPlaceholderData;
    return { parsed: enabled && settled !== "" ? (query.data ?? null) : null, current };
}

export function proposalOf(ids: number[], preset: string | null) {
    return unwrap(api.POST("/api/data/mappings/proposal", { body: { source_ids: ids, preset } }));
}
