import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import { feedbackKeys, useRefreshFeedback } from "./feedbackQueries";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type GoldenSetInfo = Schemas["GoldenSetInfo"];
export type ImportResult = Schemas["ImportResult"];
export type CandidatePage = Schemas["CandidatePage"];
export type CandidateRow = Schemas["CandidateRow"];
export type HeadlineInfo = Schemas["HeadlineInfo"];
export type HeadlineSide = Schemas["HeadlineSide"];

const PAGE = 50;

export const goldenKeys = {
    golden: (slug: string) => [...feedbackKeys.root, "golden-set", slug] as const,
    candidates: (slug: string, q: string, offset: number) =>
        [...feedbackKeys.root, "golden-set", slug, "candidates", q, offset] as const,
};

function path(slug: string) {
    return { params: { path: { name: slug } } };
}

export function useGoldenSet(slug: string) {
    return useQuery({
        queryKey: goldenKeys.golden(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/golden-set", path(slug))),
        enabled: Boolean(slug),
    });
}

export function useGoldenCandidates(slug: string, q: string, offset: number, enabled: boolean) {
    return useQuery({
        queryKey: goldenKeys.candidates(slug, q, offset),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/golden-set/candidates", {
                    params: { path: { name: slug }, query: { q, offset, limit: PAGE } },
                }),
            ),
        enabled: Boolean(slug) && enabled,
        placeholderData: keepPreviousData,
    });
}

function useRefreshGolden(slug: string) {
    const client = useQueryClient();
    const refresh = useRefreshFeedback();
    return () => {
        refresh();
        client.invalidateQueries({ queryKey: keys.versions(slug) });
        client.invalidateQueries({ queryKey: keys.datasets });
    };
}

export function useImportExamples(slug: string) {
    const refresh = useRefreshGolden(slug);
    return useMutation({
        mutationFn: (content: string) =>
            unwrap(
                api.POST("/api/models/{name}/test-examples/import", {
                    ...path(slug),
                    body: { content },
                }),
            ),
        onSuccess: refresh,
    });
}

export function usePickExamples(slug: string) {
    const refresh = useRefreshGolden(slug);
    return useMutation({
        mutationFn: (body: { dataset_version_id: number; rows: number[] }) =>
            unwrap(
                api.POST("/api/models/{name}/test-examples/from-dataset", { ...path(slug), body }),
            ),
        onSuccess: refresh,
    });
}

export function useScoreGoldenSet(slug: string) {
    const refresh = useRefreshGolden(slug);
    return useMutation({
        mutationFn: () => unwrap(api.POST("/api/models/{name}/golden-set/score", path(slug))),
        onSuccess: refresh,
    });
}

export const CANDIDATE_PAGE = PAGE;
