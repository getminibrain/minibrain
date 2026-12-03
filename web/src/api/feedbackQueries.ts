import {
    keepPreviousData,
    useInfiniteQuery,
    useMutation,
    useQuery,
    useQueryClient,
} from "@tanstack/react-query";
import { useCallback } from "react";
import { api, succeed, unwrap } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type FeedbackInfo = Schemas["FeedbackInfo"];
export type FeedbackDetail = Schemas["FeedbackDetail"];
export type FeedbackSummary = Schemas["FeedbackSummary"];
export type UntrainedFeedback = Schemas["UntrainedFeedback"];
export type FeedbackStatus = FeedbackInfo["status"];
export type PlaygroundFeedback = Schemas["PlaygroundFeedback"];
export type SaveExampleBody = Schemas["SaveExampleBody"];

export type FeedbackFilter = {
    model?: string[];
    status?: string[];
    assignee?: string[];
    q?: string;
};

const PAGE = 50;
const ROOT = ["feedback"] as const;

export const feedbackKeys = {
    root: ROOT,
    list: (filter: FeedbackFilter) => [...ROOT, "list", filter] as const,
    facets: (filter: FeedbackFilter) => [...ROOT, "facets", filter] as const,
    untrained: [...ROOT, "untrained"] as const,
    item: (id: number) => [...ROOT, "item", id] as const,
    summary: (slug: string) => [...ROOT, "summary", slug] as const,
    trainingRows: (slug: string, datasetVersion: number) =>
        [...ROOT, "training-rows", slug, datasetVersion] as const,
    examples: (slug: string) => [...ROOT, "examples", slug] as const,
    suggested: (slug: string, input: string, output: string | null) =>
        [...ROOT, "suggested-labels", slug, input, output] as const,
};

function listOrUndefined(values: string[] | undefined): string[] | undefined {
    return values && values.length > 0 ? values : undefined;
}

function serverQuery(filter: FeedbackFilter) {
    return {
        model: listOrUndefined(filter.model),
        status: listOrUndefined(filter.status),
        assignee: listOrUndefined(filter.assignee),
        q: filter.q?.trim() || undefined,
    };
}

export function useFeedbackList(filter: FeedbackFilter) {
    const query = serverQuery(filter);
    const pages = useInfiniteQuery({
        queryKey: feedbackKeys.list(query),
        queryFn: ({ pageParam }) =>
            unwrap(
                api.GET("/api/feedback", {
                    params: { query: { ...query, cursor: pageParam, limit: PAGE } },
                }),
            ),
        initialPageParam: undefined as string | undefined,
        getNextPageParam: (last) => last.next_cursor ?? undefined,
        placeholderData: keepPreviousData,
    });
    return {
        rows: pages.data?.pages.flatMap((page) => page.items) ?? [],
        total: pages.data?.pages[0]?.total,
        isLoading: pages.isLoading,
        isPlaceholder: pages.isPlaceholderData,
        error: pages.error,
        retry: () => pages.refetch(),
        hasMore: pages.hasNextPage,
        loadingMore: pages.isFetchingNextPage,
        loadMore: () => {
            if (!pages.isFetchingNextPage) {
                pages.fetchNextPage();
            }
        },
    };
}

export function useFeedbackFacets(filter: FeedbackFilter) {
    const query = serverQuery(filter);
    return useQuery({
        queryKey: feedbackKeys.facets(query),
        queryFn: () => unwrap(api.GET("/api/feedback/facets", { params: { query } })),
        placeholderData: keepPreviousData,
    });
}

function itemQuery(id: number) {
    return {
        queryKey: feedbackKeys.item(id),
        queryFn: () =>
            unwrap(
                api.GET("/api/feedback/{feedback_id}", {
                    params: { path: { feedback_id: id } },
                }),
            ),
    };
}

export function useFeedbackItem(id: number | null) {
    return useQuery({ ...itemQuery(id ?? 0), enabled: id !== null });
}

export function usePrefetchFeedback() {
    const client = useQueryClient();
    return useCallback(
        (id: number) => client.prefetchQuery({ ...itemQuery(id), staleTime: 30_000 }),
        [client],
    );
}

export function useUntrainedFeedback() {
    return useQuery({
        queryKey: feedbackKeys.untrained,
        queryFn: () => unwrap(api.GET("/api/feedback/untrained")),
    });
}

export function useFeedbackSummary(slug: string) {
    return useQuery({
        queryKey: feedbackKeys.summary(slug),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/feedback/summary", {
                    params: { path: { name: slug } },
                }),
            ),
        enabled: Boolean(slug),
    });
}

export function useFeedbackTrainingRows(slug: string, datasetVersion: number | null) {
    return useQuery({
        queryKey: feedbackKeys.trainingRows(slug, datasetVersion ?? 0),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/feedback/training-rows", {
                    params: {
                        path: { name: slug },
                        query: { dataset_version_id: datasetVersion },
                    },
                }),
            ),
        enabled: Boolean(slug) && datasetVersion !== null,
    });
}

export function useRefreshFeedback() {
    const client = useQueryClient();
    return () => client.invalidateQueries({ queryKey: ROOT });
}

export function useReview() {
    const refresh = useRefreshFeedback();
    return useMutation({
        mutationFn: (body: { id: number; decision: "accept" | "reject"; label?: string }) =>
            unwrap(
                api.POST("/api/feedback/{feedback_id}/review", {
                    params: { path: { feedback_id: body.id } },
                    body: { decision: body.decision, label: body.label ?? null },
                }),
            ),
        onSuccess: refresh,
    });
}

export function useAssign() {
    const refresh = useRefreshFeedback();
    return useMutation({
        mutationFn: (body: { id: number; mine: boolean }) =>
            unwrap(
                api.POST("/api/feedback/{feedback_id}/assign", {
                    params: { path: { feedback_id: body.id } },
                    body: { mine: body.mine },
                }),
            ),
        onSuccess: refresh,
    });
}

export function useSendFeedback(slug: string) {
    const refresh = useRefreshFeedback();
    return useMutation({
        mutationFn: (body: PlaygroundFeedback) =>
            unwrap(
                api.POST("/api/models/{name}/feedback", { params: { path: { name: slug } }, body }),
            ),
        onSuccess: refresh,
    });
}

export function useSuggestedLabels(
    slug: string,
    input: string,
    output: string | null,
    enabled = true,
) {
    return useQuery({
        queryKey: feedbackKeys.suggested(slug, input, output),
        queryFn: () =>
            unwrap(
                api.POST("/api/models/{name}/suggested-labels", {
                    params: { path: { name: slug } },
                    body: { input, output },
                }),
            ),
        enabled: enabled && Boolean(slug) && Boolean(input.trim()),
        staleTime: 60_000,
    });
}

export function useTestExamples(slug: string) {
    return useQuery({
        queryKey: feedbackKeys.examples(slug),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/test-examples", { params: { path: { name: slug } } }),
            ),
        enabled: Boolean(slug),
    });
}

export function useSaveTestExample(slug: string) {
    const client = useQueryClient();
    const refresh = useRefreshFeedback();
    return useMutation({
        mutationFn: (body: SaveExampleBody) =>
            unwrap(
                api.POST("/api/models/{name}/test-examples", {
                    params: { path: { name: slug } },
                    body,
                }),
            ),
        onSuccess: () => {
            refresh();
            client.invalidateQueries({ queryKey: keys.datasets });
        },
    });
}

export function useRemoveTestExample(slug: string) {
    const client = useQueryClient();
    const refresh = useRefreshFeedback();
    return useMutation({
        mutationFn: (id: number) =>
            succeed(
                api.DELETE("/api/models/{name}/test-examples/{feedback_id}", {
                    params: { path: { name: slug, feedback_id: id } },
                }),
            ),
        onSuccess: () => {
            refresh();
            client.invalidateQueries({ queryKey: keys.datasets });
        },
    });
}
