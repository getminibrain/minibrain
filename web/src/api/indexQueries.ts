import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import { TYPING_MS, useDebounced } from "./jobQueries";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type IndexInfo = Schemas["IndexInfo"];
export type IndexSourceInfo = Schemas["IndexSourceInfo"];
export type IndexSourceCreate = Schemas["IndexSourceCreate"];
export type IndexUpdate = Schemas["IndexUpdate"];
export type IndexDocumentInfo = Schemas["IndexDocumentInfo"];
export type IndexHit = Schemas["IndexHit"];
export type RetrievalMode = IndexInfo["retrieval"];

export const indexKeys = {
    index: (slug: string) => ["model", slug, "index"] as const,
    documents: (slug: string) => ["model", slug, "index", "documents"] as const,
};

const DOCUMENT_PAGE = 50;

export const RETRIEVAL_LABELS: Record<RetrievalMode, string> = {
    off: "Off",
    on: "On",
    required: "Required",
};

export const RETRIEVAL_HINTS: Record<RetrievalMode, string> = {
    off: "The model answers without its index.",
    on: "Each request gets the chunks that match it best.",
    required: "The model answers only when a chunk supports an answer.",
};

const ACTIVE = new Set(["queued", "running"]);

export function syncing(index: IndexInfo | undefined): boolean {
    return Boolean(index?.waiting) || ACTIVE.has(index?.job?.status ?? "");
}

export function useIndex(slug: string) {
    return useQuery({
        queryKey: indexKeys.index(slug),
        queryFn: () =>
            unwrap(api.GET("/api/models/{name}/index", { params: { path: { name: slug } } })),
        refetchInterval: (query) => (syncing(query.state.data) ? 2000 : false),
    });
}

export function useIndexDocuments(slug: string, search: string, enabled: boolean) {
    const q = useDebounced(search.trim(), TYPING_MS);
    const pages = useInfiniteQuery({
        queryKey: [...indexKeys.documents(slug), q] as const,
        queryFn: ({ pageParam }) =>
            unwrap(
                api.GET("/api/models/{name}/index/documents", {
                    params: {
                        path: { name: slug },
                        query: { q: q || undefined, cursor: pageParam, limit: DOCUMENT_PAGE },
                    },
                }),
            ),
        initialPageParam: undefined as string | undefined,
        getNextPageParam: (last) => last.next_cursor ?? undefined,
        placeholderData: keepPreviousData,
        enabled,
    });
    return {
        rows: pages.data?.pages.flatMap((page) => page.items) ?? [],
        total: pages.data?.pages[0]?.total,
        searched: q,
        isLoading: pages.isLoading,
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
