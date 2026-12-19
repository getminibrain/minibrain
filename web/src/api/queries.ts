import { keepPreviousData, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    type BaseModelDetail,
    type JobInfo,
    type ModelDetail,
    type ModelRow,
    type VersionInfo,
    api,
    unwrap,
} from "./client";

const ACTIVE_JOB = new Set(["queued", "running"]);
const ACTIVE_VERSION = new Set(["training", "evaluating", "deleting"]);
const POLL_MS = 2000;
export const MODELS_POLL_MS = POLL_MS;

export const keys = {
    models: ["models"] as const,
    model: (slug: string) => ["model", slug] as const,
    preview: (slug: string) => ["model", slug, "preview"] as const,
    golden: (slug: string) => ["model", slug, "golden"] as const,
    versions: (slug: string) => ["model", slug, "versions"] as const,
    apiKeys: ["keys"] as const,
    allModels: ["all-models"] as const,
    catalog: ["catalog"] as const,
    baseModel: (key: string) => ["all-models", "base", key] as const,
    datasets: ["datasets"] as const,
    dataset: (slug: string) => ["datasets", slug] as const,
    datasetPreview: (slug: string) => ["datasets", slug, "preview"] as const,
    sources: ["sources"] as const,
    sourceRows: (id: number) => ["sources", id, "rows"] as const,
    sourceStats: (id: number) => ["sources", id, "stats"] as const,
    presets: ["presets"] as const,
    sqlDatabases: ["sql-databases"] as const,
    judge: ["settings", "judge"] as const,
    safety: ["settings", "safety"] as const,
    answers: (slug: string, number: number) => ["model", slug, "answers", number] as const,
    answerChecks: (slug: string) => ["model", slug, "answer-checks"] as const,
    versionFiles: (slug: string, number: number) => ["model", slug, "files", number] as const,
    promptLayout: (slug: string, number: number) =>
        ["model", slug, "prompt-layout", number] as const,
    versionExports: (slug: string, number: number) => ["model", slug, "exports", number] as const,
    modelPage: (name: string) => ["all-models", "page", name] as const,
    placement: (name: string) => ["all-models", "placement", name] as const,
};

const MOVING_MODEL = new Set(["downloading", "importing"]);
const MOVING_ACTIVITY = new Set(["running", "queued"]);

function isModelMoving(row: ModelRow): boolean {
    return (
        MOVING_MODEL.has(row.availability.state) ||
        MOVING_ACTIVITY.has(row.activity.state) ||
        row.deployment.state === "starting" ||
        row.teardown?.state === "running"
    );
}

export function loadAllModels() {
    return unwrap(api.GET("/api/models", {}));
}

const modelPath = (name: string) => ({ params: { path: { name } } });

async function loadDetail(name: string) {
    return unwrap(api.GET("/api/models/{name}", modelPath(name)));
}

async function loadCustomModel(name: string): Promise<ModelDetail> {
    const found = await loadDetail(name);
    if (found.kind !== "custom") {
        throw new Error(`${name} is a base model, not a custom model`);
    }
    return found;
}

async function loadBaseModel(name: string): Promise<BaseModelDetail> {
    const found = await loadDetail(name);
    if (found.kind !== "base") {
        throw new Error(`${name} is a custom model, not a base model`);
    }
    return found;
}

export function isActiveJob(job: JobInfo): boolean {
    return ACTIVE_JOB.has(job.status);
}

export function isUnfinishedJob(job: JobInfo): boolean {
    return isActiveJob(job) || job.status === "paused";
}

function isActiveVersion(version: VersionInfo): boolean {
    return ACTIVE_VERSION.has(version.status);
}

function generalRunning(version: VersionInfo): boolean {
    return ACTIVE_JOB.has(version.general?.state ?? "");
}

export function useModels() {
    return useQuery({
        queryKey: keys.models,
        queryFn: () => unwrap(api.GET("/api/models", { params: { query: { kind: "custom" } } })),
        refetchInterval: (query) =>
            query.state.data?.some((item) => item.active_jobs > 0) ? POLL_MS : false,
    });
}

export function useModel(slug: string) {
    return useQuery({
        queryKey: keys.model(slug),
        queryFn: () => loadCustomModel(slug),
        refetchInterval: (query) => ((query.state.data?.active_jobs ?? 0) > 0 ? POLL_MS : false),
        enabled: slug !== "",
    });
}

export function usePreview(slug: string, enabled: boolean) {
    return useQuery({
        queryKey: keys.preview(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/preview", modelPath(slug))),
        enabled,
        retry: false,
    });
}

export function useDatasets(enabled = true) {
    return useQuery({
        queryKey: keys.datasets,
        queryFn: () => unwrap(api.GET("/api/datasets")),
        enabled,
    });
}

export function useDemoData() {
    return useQuery({
        queryKey: ["demo-data"],
        queryFn: () => unwrap(api.GET("/api/demo-data")),
        staleTime: Number.POSITIVE_INFINITY,
    });
}

export function useSources() {
    return useQuery({ queryKey: keys.sources, queryFn: () => unwrap(api.GET("/api/sources")) });
}

const sourcePath = (id: number) => ({ params: { path: { source_id: id } } });

export function useSourceRows(id: number, rows?: number, enabled = true) {
    return useQuery({
        enabled,
        queryKey: [...keys.sourceRows(id), rows ?? null],
        queryFn: () =>
            unwrap(
                api.GET("/api/sources/{source_id}/rows", {
                    params: { path: { source_id: id }, query: rows ? { rows } : {} },
                }),
            ),
        placeholderData: keepPreviousData,
        retry: false,
    });
}

function sourceStatsQuery(id: number) {
    return {
        queryKey: keys.sourceStats(id),
        queryFn: () => unwrap(api.GET("/api/sources/{source_id}/stats", sourcePath(id))),
        retry: false,
        staleTime: 5 * 60_000,
    };
}

export function useSourceStats(id: number) {
    return useQuery(sourceStatsQuery(id));
}

export function useSourcesStats(ids: number[]) {
    return useQueries({ queries: ids.map(sourceStatsQuery) });
}

export function useDatasetPreview(slug: string, enabled: boolean, rows?: number) {
    return useQuery({
        queryKey: [...keys.datasetPreview(slug), rows ?? null],
        queryFn: () =>
            unwrap(
                api.GET("/api/datasets/{slug}/preview", {
                    params: { path: { slug }, query: rows ? { rows } : {} },
                }),
            ),
        placeholderData: keepPreviousData,
        enabled,
        retry: false,
    });
}

export function useGolden(slug: string, enabled: boolean) {
    return useQuery({
        queryKey: keys.golden(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/golden", modelPath(slug))),
        enabled,
    });
}

export function useVersions(slug: string) {
    const client = useQueryClient();
    return useQuery({
        queryKey: keys.versions(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/versions", modelPath(slug))),
        refetchInterval: (query) =>
            query.state.data?.some(
                (version) => isActiveVersion(version) || generalRunning(version),
            ) || (client.getQueryData<ModelDetail>(keys.model(slug))?.active_jobs ?? 0) > 0
                ? POLL_MS
                : false,
        enabled: slug !== "",
    });
}

const ACTIVE_JOBS_LIMIT = 200;

export function useActiveJobs(enabled: boolean) {
    return useQuery({
        queryKey: ["jobs", "active"] as const,
        queryFn: () =>
            unwrap(
                api.GET("/api/jobs", {
                    params: {
                        query: {
                            status: ["queued", "running", "paused"],
                            limit: ACTIVE_JOBS_LIMIT,
                        },
                    },
                }),
            ).then((page) => page.items),
        enabled,
        refetchInterval: enabled ? POLL_MS : false,
    });
}

export function useJob(id: number | null) {
    return useQuery({
        queryKey: ["jobs", "detail", id] as const,
        queryFn: () =>
            unwrap(api.GET("/api/jobs/{job_id}", { params: { path: { job_id: id ?? 0 } } })),
        enabled: id !== null,
        refetchInterval: (query) =>
            query.state.data && isActiveJob(query.state.data) ? POLL_MS : false,
    });
}

export function useKeys(enabled = true) {
    return useQuery({
        queryKey: keys.apiKeys,
        queryFn: () => unwrap(api.GET("/api/keys")),
        enabled,
    });
}

export function useKeyExpiry(enabled: boolean) {
    return useQuery({
        queryKey: [...keys.apiKeys, "expiry"],
        queryFn: () => unwrap(api.GET("/api/keys/expiry")),
        enabled,
    });
}

export function useRecentJobs(limit = 15) {
    return useQuery({
        queryKey: ["jobs", limit] as const,
        queryFn: () =>
            unwrap(api.GET("/api/jobs", { params: { query: { limit } } })).then(
                (page) => page.items,
            ),
        refetchInterval: (query) => (query.state.data?.some(isActiveJob) ? POLL_MS : false),
    });
}

export function useSystem() {
    return useQuery({
        queryKey: ["system"] as const,
        queryFn: () => unwrap(api.GET("/api/system")),
        refetchInterval: 5000,
    });
}

export function usePools() {
    return useQuery({
        queryKey: ["compute", "pools"] as const,
        queryFn: () => unwrap(api.GET("/api/compute/pools")),
        refetchInterval: 10000,
    });
}

export function useGateways() {
    return useQuery({
        queryKey: ["compute", "gateways"] as const,
        queryFn: () => unwrap(api.GET("/api/compute/gateways")),
        refetchInterval: 10000,
    });
}

export function useInfrastructure() {
    return useQuery({
        queryKey: ["infrastructure"] as const,
        queryFn: () => unwrap(api.GET("/api/system/infrastructure")),
        refetchInterval: 30000,
    });
}

export function useAllModels() {
    return useQuery({
        queryKey: keys.allModels,
        queryFn: loadAllModels,
        refetchInterval: (query) => (query.state.data?.some(isModelMoving) ? POLL_MS : 15000),
    });
}

export function useCatalog(pool?: string) {
    return useQuery({
        queryKey: [...keys.catalog, pool ?? ""],
        queryFn: () => unwrap(api.GET("/api/catalog", { params: { query: { pool } } })),
        refetchInterval: (query) => {
            const moving = query.state.data?.entries.some((entry) =>
                entry.added.some(
                    (added) => added.removing || MOVING_MODEL.has(added.availability.state),
                ),
            );
            const sync = query.state.data?.sync_job;
            return moving || (sync && isActiveJob(sync)) ? POLL_MS : 30000;
        },
    });
}

export function useBaseModel(key: string) {
    return useQuery({
        queryKey: keys.baseModel(key),
        queryFn: () => loadBaseModel(key),
        refetchInterval: (query) =>
            query.state.data && isModelMoving(query.state.data) ? POLL_MS : 15000,
        enabled: key !== "",
    });
}

export function usePresets() {
    return useQuery({
        queryKey: keys.presets,
        queryFn: () => unwrap(api.GET("/api/presets")),
        staleTime: Number.POSITIVE_INFINITY,
    });
}

export function useSqlDatabases(enabled: boolean) {
    return useQuery({
        queryKey: keys.sqlDatabases,
        queryFn: () => unwrap(api.GET("/api/sql-databases")),
        enabled,
    });
}

export function useJudgeSetting() {
    return useQuery({
        queryKey: keys.judge,
        queryFn: () => unwrap(api.GET("/api/settings/judge")),
    });
}

export function useVersionAnswers(slug: string, number: number, enabled: boolean) {
    return useQuery({
        queryKey: keys.answers(slug, number),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/versions/{number}/answers", {
                    params: { path: { name: slug, number } },
                }),
            ),
        enabled,
    });
}

export function useAnswerChecks(slug: string, enabled: boolean) {
    return useQuery({
        queryKey: keys.answerChecks(slug),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/answer-checks", { params: { path: { name: slug } } }),
            ),
        enabled,
        staleTime: 60_000,
    });
}

export function useVersionFiles(slug: string, number: number | null | undefined) {
    return useQuery({
        queryKey: keys.versionFiles(slug, number ?? -1),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/versions/{number}/files", {
                    params: { path: { name: slug, number: number ?? 0 } },
                }),
            ),
        enabled: number !== null && number !== undefined,
        staleTime: Number.POSITIVE_INFINITY,
    });
}

export function usePromptLayout(slug: string, number: number) {
    return useQuery({
        queryKey: keys.promptLayout(slug, number),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/versions/{number}/prompt-layout", {
                    params: { path: { name: slug, number } },
                }),
            ),
        staleTime: 60_000,
    });
}

export function usePlacement(
    name: string,
    enabled: boolean,
    base: string | null = null,
    version: number | null = null,
) {
    return useQuery({
        queryKey: [...keys.placement(name), base ?? "", version ?? ""],
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/placement", {
                    params: {
                        path: { name },
                        query: { base: base ?? undefined, version: version ?? undefined },
                    },
                }),
            ),
        enabled,
        refetchInterval: enabled ? 10000 : false,
    });
}

export function usePlacements(names: string[], enabled: boolean) {
    return useQueries({
        queries: names.map((name) => ({
            queryKey: keys.placement(name),
            queryFn: () => unwrap(api.GET("/api/models/{name}/placement", modelPath(name))),
            enabled,
            refetchInterval: enabled ? 10000 : (false as const),
        })),
    });
}

export function useModelPage(name: string) {
    return useQuery({
        queryKey: keys.modelPage(name),
        queryFn: () => unwrap(api.GET("/api/models/{name}/overview", modelPath(name))),
        refetchInterval: 30000,
    });
}

export function useApiName(name: string) {
    const wanted = name.trim();
    return useQuery({
        queryKey: ["all-models", "api-name", wanted],
        queryFn: () => unwrap(api.GET("/api/models/name", { params: { query: { name: wanted } } })),
        enabled: wanted.length > 0,
        placeholderData: (previous) => previous,
    });
}

export function useReservedName(name: string | null) {
    const wanted = name?.split("@")[0] ?? "";
    return useQuery({
        queryKey: ["all-models", "reserved", wanted],
        queryFn: async () => {
            const { data } = await api.GET("/api/reserved-names/{name}", {
                params: { path: { name: wanted } },
            });
            return data ?? null;
        },
        enabled: wanted.length > 0,
    });
}

export function useVersionExports(slug: string, number: number | null) {
    return useQuery({
        queryKey: keys.versionExports(slug, number ?? -1),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/versions/{number}/exports", {
                    params: { path: { name: slug, number: number ?? 0 } },
                }),
            ),
        enabled: number !== null,
        refetchInterval: (query) =>
            query.state.data?.some((item) => ACTIVE_JOB.has(item.state)) ? POLL_MS : false,
    });
}
