import { useQueries } from "@tanstack/react-query";
import { useMemo } from "react";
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
import { bytes } from "~/lib/time";

export const RUNS_HERE_INFO =
    "Fits in the memory of one GPU, of several GPUs of one machine with SGLang or vLLM, or of a machine without one, in one of your compute pools, on demand ones included.";

export const RUN_MEMORY_INFO =
    "Memory on each GPU, estimated from the weights; a model larger than one GPU splits across 2, 4 or 8 GPUs of one machine with SGLang or vLLM. Longer context and larger batches need more.";

export const TRAINS_HERE_INFO =
    "A machine that runs training jobs in one of your compute pools has the memory to train it.";

export const TRAIN_MEMORY_INFO =
    "The least memory to train on the pool's machine that would train it, one 512-token row at a time with gradient checkpointing: QLoRA 4-bit where that GPU has bitsandbytes, else LoRA (32-bit on a CPU, and on a Mac 32-bit or, where that does not fit, 16-bit), per GPU when it is sharded over several GPUs of one machine. Until a machine that trains reports its memory, the figure for QLoRA on an NVIDIA GPU.";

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

export type TrainNeed = { bytes: number; method: string };

function trainMethod(train: TrainFitInfo): string {
    if (train.reference) {
        return "QLoRA, on an NVIDIA GPU";
    }
    const method = train.strategy === "qlora" ? "QLoRA" : "LoRA";
    return train.gpus && train.gpus > 1 ? `${method}, each of ${train.gpus} GPUs` : method;
}

export function trainNeed(train: TrainFitInfo | null | undefined): TrainNeed | null {
    if (!train || train.needed_bytes === null) {
        return null;
    }
    return { bytes: train.needed_bytes, method: trainMethod(train) };
}

export function trainText(need: TrainNeed | null): string {
    return need ? `${bytes(need.bytes)} (${need.method})` : "Serve only";
}

export function trainMemory(variant: CatalogVariantInfo | null | undefined): TrainNeed | null {
    return trainNeed(variant?.train_fit);
}

function least<T>(items: T[], size: (item: T) => number): T | null {
    return items.reduce<T | null>(
        (found, item) => (found === null || size(item) < size(found) ? item : found),
        null,
    );
}

export function leastTrainMemory(entry: CatalogEntry): TrainNeed | null {
    const found = entry.variants
        .map(trainMemory)
        .filter((need): need is TrainNeed => need !== null);
    return least(found, (need) => need.bytes);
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

function useMatching(entries: CatalogEntry[], test: (entry: CatalogEntry) => boolean): RunsHere {
    const found = entries
        .filter(test)
        .map((entry) => entry.id)
        .join("\n");
    return useMemo(() => {
        const ids = new Set(found.split("\n"));
        return (entry) => Boolean(entry && ids.has(entry.id));
    }, [found]);
}

export function useRunsHere(catalog: CatalogResponse | undefined): RunsHere {
    return useMatching(usePoolEntries(catalog), runsAnywhere);
}

export function useTrainsHere(catalog: CatalogResponse | undefined): RunsHere {
    return useMatching(usePoolEntries(catalog), trainsAnywhere);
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

export function installTrainFit(pools: PoolFit[]): TrainFitInfo | null {
    const known = pools
        .map((pool) => pool.trainFit)
        .filter((fit): fit is TrainFitInfo => fit?.needed_bytes != null);
    const trains = known.filter((fit) => fit.level === "fits");
    const measured = known.filter((fit) => !fit.reference);
    const chosen = trains.length > 0 ? trains : measured.length > 0 ? measured : known;
    return least(chosen, (fit) => fit.needed_bytes ?? Number.POSITIVE_INFINITY);
}
