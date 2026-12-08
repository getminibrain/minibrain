import type { PickOption } from "obp-ui";
import type { DatasetSummary } from "~/api/client";
import { type DatasetFolder, useDatasetFolders } from "~/api/dataQueries";
import { DemoBadge } from "~/components/DemoBadge";

function folderPaths(folders: DatasetFolder[]): Map<number, string> {
    const byId = new Map(folders.map((folder) => [folder.id, folder]));
    const path = (folder: DatasetFolder, seen: Set<number>): string => {
        const parent = folder.parent_id === null ? undefined : byId.get(folder.parent_id);
        if (!parent || seen.has(parent.id)) {
            return folder.name;
        }
        return `${path(parent, new Set([...seen, folder.id]))} / ${folder.name}`;
    };
    return new Map(folders.map((folder) => [folder.id, path(folder, new Set([folder.id]))]));
}

export function DatasetLabel({ dataset }: { dataset: DatasetSummary }) {
    return (
        <span className="flex min-w-0 items-center gap-2">
            <span className="truncate">{dataset.name}</span>
            <DemoBadge demo={dataset.demo} />
        </span>
    );
}

export function useDatasetOptions(
    datasets: DatasetSummary[],
    describe: (dataset: DatasetSummary) => Partial<PickOption>,
): PickOption[] {
    const folders = useDatasetFolders();
    const paths = folderPaths(folders.data ?? []);
    return datasets.map((dataset) => ({
        value: dataset.slug,
        label: <DatasetLabel dataset={dataset} />,
        text: dataset.name,
        group: dataset.folder_id == null ? undefined : paths.get(dataset.folder_id),
        ...describe(dataset),
    }));
}
