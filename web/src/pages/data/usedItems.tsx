import { IconBox, IconTable } from "@tabler/icons-react";
import type { DatasetSummary } from "~/api/client";
import type { UsedItem } from "./UsedBy";
import { datasetHref } from "./catalogue";
import { modelHref } from "./parts";

export function modelsUsing(dataset: DatasetSummary): UsedItem[] {
    return dataset.models.map((slug, at) => ({
        key: slug,
        name: dataset.model_names?.[at] ?? slug,
        href: modelHref(slug),
        icon: <IconBox />,
    }));
}

export function datasetsReading(datasets: DatasetSummary[]): UsedItem[] {
    return datasets.map((dataset) => ({
        key: dataset.slug,
        name: dataset.name,
        href: datasetHref(dataset.slug),
        icon: <IconTable />,
    }));
}
