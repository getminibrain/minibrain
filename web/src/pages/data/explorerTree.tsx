import { IconFileImport, IconFolder, IconStack2, IconTable } from "@tabler/icons-react";
import { Badge, FileName, type TreeNode } from "obp-ui";
import type { DatasetSummary, SourceSummary } from "~/api/client";
import type { DatasetFolder } from "~/api/dataQueries";
import {
    DATASETS_GROUP,
    type FolderIndex,
    SOURCES_GROUP,
    SOURCE_GROUPS,
    TABLE_FORMATS,
    datasetText,
    datasetsInside,
    inGroup,
    itemHref,
    sourceRef,
    sourceText,
    tableFormat,
} from "./catalogue";
import { GroupIcon, SourceIcon } from "./icons";

function linked(node: TreeNode): TreeNode {
    return { ...node, href: node.id, children: node.children?.map(linked) };
}

function sourceNode(source: SourceSummary): TreeNode {
    const id = itemHref(sourceRef(source));
    const format = tableFormat(source.kind);
    if (format) {
        return {
            id,
            label: source.name,
            icon: <SourceIcon source={source} />,
            meta: <Badge variant="outline">{TABLE_FORMATS[format].short}</Badge>,
        };
    }
    if (source.kind !== "upload") {
        return { id, label: source.name, icon: <SourceIcon source={source} /> };
    }
    return {
        id,
        label: <FileName name={source.name} />,
        textValue: source.name,
        icon: <SourceIcon source={source} />,
    };
}

function folderNodes(index: FolderIndex, parent: number | null): TreeNode[] {
    const folders = (index.folders.get(parent) ?? []).map((folder) => ({
        id: itemHref({ kind: "folder", id: folder.id }),
        label: folder.name,
        icon: <IconFolder />,
        meta: datasetsInside(index, folder.id).length,
        draggable: true,
        droppable: true,
        children: folderNodes(index, folder.id),
    }));
    const datasets = (index.datasets.get(parent) ?? []).map((dataset) => ({
        id: itemHref({ kind: "dataset", id: dataset.slug }),
        label: dataset.name,
        icon: <IconTable />,
        draggable: true,
    }));
    return [...folders, ...datasets];
}

export function buildTree(
    sources: SourceSummary[],
    datasets: DatasetSummary[],
    index: FolderIndex,
): TreeNode[] {
    const datasetGroup: TreeNode = {
        id: itemHref(DATASETS_GROUP),
        label: "Datasets",
        icon: <IconStack2 />,
        meta: datasets.length,
        droppable: true,
        children: folderNodes(index, null),
    };
    const sourceGroups = SOURCE_GROUPS.map((group) => {
        const members = sources.filter((source) => inGroup(source, group));
        return {
            id: itemHref({ kind: "group", id: group.id }),
            label: group.label,
            icon: <GroupIcon group={group.id} />,
            meta: members.length,
            children: members.map(sourceNode),
        };
    });
    const sourcesGroup: TreeNode = {
        id: itemHref(SOURCES_GROUP),
        label: "Sources",
        icon: <IconFileImport />,
        meta: sources.length,
        children: sourceGroups,
    };
    return [datasetGroup, sourcesGroup].map(linked);
}

export function searchIndex(
    sources: SourceSummary[],
    datasets: DatasetSummary[],
    folders: DatasetFolder[],
): Map<string, string> {
    const index = new Map<string, string>();
    index.set(itemHref(DATASETS_GROUP), "datasets");
    index.set(itemHref(SOURCES_GROUP), "sources");
    for (const { id, label } of SOURCE_GROUPS) {
        index.set(itemHref({ kind: "group", id }), label.toLowerCase());
    }
    for (const folder of folders) {
        index.set(itemHref({ kind: "folder", id: folder.id }), folder.name.toLowerCase());
    }
    for (const source of sources) {
        index.set(itemHref(sourceRef(source)), sourceText(source));
    }
    for (const dataset of datasets) {
        index.set(itemHref({ kind: "dataset", id: dataset.slug }), datasetText(dataset));
    }
    return index;
}

export function allBranches(nodes: TreeNode[]): string[] {
    return nodes.flatMap((node) =>
        node.children?.length ? [node.id, ...allBranches(node.children)] : [],
    );
}
