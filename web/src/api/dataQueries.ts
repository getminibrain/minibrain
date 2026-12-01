import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type DatasetVersionInfo = Schemas["DatasetVersionInfo"];
export type DatasetVersionStats = Schemas["DatasetVersionStats"];
export type DatasetVersionRows = Schemas["DatasetVersionRows"];
export type ChangeInfo = Schemas["ChangeInfo"];
export type DataSettings = Schemas["DataSettings"];
export type DatasetFolder = Schemas["DatasetFolderInfo"];
export type DatasetVersionDiff = Schemas["DatasetVersionDiff"];
export type ChangedRow = Schemas["ChangedRowInfo"];
export type ChangeKind = ChangedRow["change"];

const CHANGED_ROWS = 100;

export const dataKeys = {
    folderRoots: ["data", "folders"] as const,
    datasetFolders: ["datasetFolders"] as const,
    datasetVersions: (slug: string) => ["datasets", slug, "versions"] as const,
    datasetVersionStats: (id: number) => ["dataset-versions", id, "stats"] as const,
    datasetVersionRows: (id: number, rows: number) =>
        ["dataset-versions", id, "rows", rows] as const,
    datasetVersionDiff: (from: number, to: number) =>
        ["dataset-versions", from, "diff", to] as const,
    changedRows: (from: number, to: number, kinds: ChangeKind[], search: string) =>
        ["dataset-versions", from, "diff", to, "rows", kinds, search] as const,
    settings: ["settings", "data"] as const,
};

export function useFolderRoots() {
    return useQuery({
        queryKey: dataKeys.folderRoots,
        queryFn: () => unwrap(api.GET("/api/data/folders")),
    });
}

export function useDatasetFolders() {
    return useQuery({
        queryKey: dataKeys.datasetFolders,
        queryFn: () => unwrap(api.GET("/api/dataset-folders")),
    });
}

export function useDatasetVersions(slug: string, enabled = true) {
    return useQuery({
        queryKey: dataKeys.datasetVersions(slug),
        queryFn: () =>
            unwrap(api.GET("/api/datasets/{slug}/versions", { params: { path: { slug } } })),
        enabled: enabled && slug !== "",
    });
}

export function useDatasetVersionStats(id: number | null | undefined) {
    return useQuery({
        queryKey: dataKeys.datasetVersionStats(id ?? 0),
        queryFn: () =>
            unwrap(
                api.GET("/api/dataset-versions/{dataset_version_id}/stats", {
                    params: { path: { dataset_version_id: id ?? 0 } },
                }),
            ),
        enabled: typeof id === "number",
        staleTime: Number.POSITIVE_INFINITY,
        retry: false,
    });
}

export function useDatasetVersionRows(id: number | null | undefined, rows: number) {
    return useQuery({
        queryKey: dataKeys.datasetVersionRows(id ?? 0, rows),
        queryFn: () =>
            unwrap(
                api.GET("/api/dataset-versions/{dataset_version_id}/rows", {
                    params: { path: { dataset_version_id: id ?? 0 }, query: { rows } },
                }),
            ),
        enabled: typeof id === "number",
        staleTime: Number.POSITIVE_INFINITY,
        placeholderData: keepPreviousData,
        retry: false,
    });
}

export function useDataSettings() {
    return useQuery({
        queryKey: dataKeys.settings,
        queryFn: () => unwrap(api.GET("/api/settings/data")),
    });
}

export function useDatasetVersionDiff(from: number, to: number) {
    return useQuery({
        queryKey: dataKeys.datasetVersionDiff(from, to),
        queryFn: () =>
            unwrap(
                api.GET("/api/dataset-versions/{dataset_version_id}/diff/{other_id}", {
                    params: { path: { dataset_version_id: from, other_id: to } },
                }),
            ),
        staleTime: Number.POSITIVE_INFINITY,
        retry: false,
    });
}

export function useChangedRows(from: number, to: number, kinds: ChangeKind[], search: string) {
    const pages = useInfiniteQuery({
        queryKey: dataKeys.changedRows(from, to, kinds, search),
        queryFn: ({ pageParam }) =>
            unwrap(
                api.GET("/api/dataset-versions/{dataset_version_id}/diff/{other_id}/rows", {
                    params: {
                        path: { dataset_version_id: from, other_id: to },
                        query: { change: kinds, search, offset: pageParam, rows: CHANGED_ROWS },
                    },
                }),
            ),
        initialPageParam: 0,
        getNextPageParam: (last) => {
            const next = last.offset + last.rows.length;
            return last.rows.length > 0 && next < last.total ? next : undefined;
        },
        placeholderData: keepPreviousData,
        staleTime: Number.POSITIVE_INFINITY,
        retry: false,
    });
    return {
        rows: pages.data?.pages.flatMap((page) => page.rows) ?? [],
        total: pages.data?.pages[0]?.total,
        counts: pages.data?.pages[0]?.counts,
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
