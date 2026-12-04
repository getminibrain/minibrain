import { useQueries } from "@tanstack/react-query";
import {
    type CatalogEntry,
    type CatalogResponse,
    type CatalogVariantInfo,
    type FitInfo,
    type TrainFitInfo,
    api,
    unwrap,
} from "~/api/client";
import { keys } from "~/api/queries";

export const RUNS_HERE_INFO =
    "Fits in the memory of one GPU, or of a machine without one, in one of your compute pools, on demand ones included. minibrain runs each model on one GPU.";

export const ONE_GPU =
    "minibrain runs each model on one GPU, so To run is the memory that GPU needs; a model larger than every GPU you have does not run here.";

export const TRAINS_HERE_INFO =
    "A machine that runs training jobs in one of your compute pools has the memory to train it.";

export const TRAIN_MEMORY_INFO =
    "Memory to train with QLoRA 4-bit and gradient checkpointing on an NVIDIA GPU, one 512-token row at a time.";

export type RunsHere = (entry: CatalogEntry | null | undefined) => boolean;

export function runnable(level: FitInfo["level"]): boolean {
    return level === "fits" || level === "limited";
}

function runsAnywhere(entry: CatalogEntry): boolean {
    return entry.variants.some((variant) => runnable(variant.fit.level));
}

function trainsAnywhere(entry: CatalogEntry): boolean {
    return entry.variants.some((variant) => variant.train_fit.level === "fits");
}

export function trainMemory(variant: CatalogVariantInfo | null | undefined): number | null {
    return variant?.train_fit.qlora_bytes ?? null;
}

export function leastTrainMemory(entry: CatalogEntry): number | null {
    const found = entry.variants
        .map(trainMemory)
        .filter((value): value is number => value !== null);
    return found.length > 0 ? Math.min(...found) : null;
}

function usePoolEntries(catalog: CatalogResponse | undefined): CatalogEntry[] {
    const others = (catalog?.pools ?? []).filter((pool) => pool.name !== catalog?.pool);
    const lists = useQueries({
        queries: others.map((pool) => ({
            queryKey: [...keys.catalog, pool.name],
            queryFn: () =>
                unwrap(api.GET("/api/catalog", { params: { query: { pool: pool.name } } })),
        })),
        combine: (results) => results.flatMap((result) => result.data?.entries ?? []),
    });
    return [...(catalog?.entries ?? []), ...lists];
}

function matching(entries: CatalogEntry[], test: (entry: CatalogEntry) => boolean): RunsHere {
    const ids = new Set(entries.filter(test).map((entry) => entry.id));
    return (entry) => Boolean(entry && ids.has(entry.id));
}

export function useRunsHere(catalog: CatalogResponse | undefined): RunsHere {
    return matching(usePoolEntries(catalog), runsAnywhere);
}

export function useTrainsHere(catalog: CatalogResponse | undefined): RunsHere {
    return matching(usePoolEntries(catalog), trainsAnywhere);
}

export type PoolFit = {
    name: string;
    fit: FitInfo | null;
    trainFit: TrainFitInfo | null;
    checked: boolean;
};

export function usePoolFits(
    catalog: CatalogResponse | undefined,
    entryId: string | null | undefined,
    variantId: string | null | undefined,
): PoolFit[] {
    const others = (catalog?.pools ?? []).filter((pool) => pool.name !== catalog?.pool);
    const lists = useQueries({
        queries: others.map((pool) => ({
            queryKey: [...keys.catalog, pool.name],
            queryFn: () =>
                unwrap(api.GET("/api/catalog", { params: { query: { pool: pool.name } } })),
            enabled: Boolean(entryId),
        })),
        combine: (results) => results.map((result) => result.data?.entries ?? null),
    });
    if (!catalog) {
        return [];
    }
    const all = [
        { name: catalog.pool, entries: catalog.entries },
        ...others.map((pool, index) => ({ name: pool.name, entries: lists[index] ?? null })),
    ];
    return all.map((pool) => {
        const variant = pool.entries
            ?.find((entry) => entry.id === entryId)
            ?.variants.find((item) => item.id === variantId);
        return {
            name: pool.name,
            fit: variant?.fit ?? null,
            trainFit: variant?.train_fit ?? null,
            checked: pool.entries !== null,
        };
    });
}
