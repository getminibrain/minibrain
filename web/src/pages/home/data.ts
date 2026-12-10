import { useAllModels, useModels, useRecentJobs } from "~/api/queries";
import {
    type ListModel,
    attention,
    combinedUsage,
    deployed,
    listModels,
    updatedAt,
    usageOf,
} from "~/pages/models/list/model";

export const SHOWN_MODELS = 5;

function liveRequests(model: ListModel): number {
    return deployed(model) ? (usageOf(model)?.total ?? 0) : 0;
}

function shownModels(models: ListModel[]): ListModel[] {
    return models
        .filter((model) => model.kind === "custom" || deployed(model))
        .sort(
            (left, right) =>
                Number(attention(right)) - Number(attention(left)) ||
                Number(deployed(right)) - Number(deployed(left)) ||
                liveRequests(right) - liveRequests(left) ||
                updatedAt(right).localeCompare(updatedAt(left)),
        );
}

export function useHomeData() {
    const custom = useModels();
    const all = useAllModels();
    const jobs = useRecentJobs(6);
    return {
        custom,
        all,
        jobs,
        shown: all.data ? shownModels(listModels(all.data)) : [],
        usage: all.data ? combinedUsage(all.data.map((row) => row.usage)) : undefined,
    };
}

export type HomeData = ReturnType<typeof useHomeData>;
