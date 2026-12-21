import {
    keepPreviousData,
    useInfiniteQuery,
    useMutation,
    useQuery,
    useQueryClient,
} from "@tanstack/react-query";
import { ApiError, api, unwrap } from "./client";
import { morePages } from "./paging";
import type { components } from "./schema";

type Schemas = components["schemas"];

export type DatasetVersionInfo = Schemas["DatasetVersionInfo"];
export type DatasetVersionStats = Schemas["DatasetVersionStats"];
export type ChangeInfo = Schemas["ChangeInfo"];
export type DataSettings = Schemas["DataSettings"];
export type DatasetFolder = Schemas["DatasetFolderInfo"];
export type DatasetVersionDiff = Schemas["DatasetVersionDiff"];
export type ChangedRow = Schemas["ChangedRowInfo"];
export type ChangeKind = ChangedRow["change"];
export type DatasetVersionIntegrity = Schemas["DatasetVersionIntegrity"];
export type DamagedFile = Schemas["DamagedArtifactInfo"];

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

export function damagedFile(error: unknown): DamagedFile | null {
    if (!(error instanceof ApiError) || error.status !== 409) {
        return null;
    }
    const body = error.body as Partial<DamagedFile> | null;
    return typeof body?.artifact === "string"
        ? { detail: error.message, artifact: body.artifact, repair: body.repair ?? null }
        : null;
}

export function useVerifyDatasetVersion(id: number) {
    return useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/dataset-versions/{dataset_version_id}/verify", {
                    params: { path: { dataset_version_id: id } },
                }),
            ),
    });
}

export function useRepairDatasetVersion(id: number) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/dataset-versions/{dataset_version_id}/repair", {
                    params: { path: { dataset_version_id: id } },
                }),
            ),
        onSuccess: () =>
            Promise.all([
                client.invalidateQueries({ queryKey: ["dataset-versions", id] }),
                client.invalidateQueries({ queryKey: ["dataset-version", id] }),
            ]),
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

const NAMES_POLL_MS = 2000;

export function useDataSettings() {
    return useQuery({
        queryKey: dataKeys.settings,
        queryFn: () => unwrap(api.GET("/api/settings/data")),
        refetchInterval: (query) =>
            ["queued", "running"].includes(query.state.data?.names.job?.status ?? "")
                ? NAMES_POLL_MS
                : false,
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
        ...morePages(pages),
    };
}
