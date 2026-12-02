import type { DatasetSummary, SourceSummary } from "~/api/client";
import type { DatasetFolder } from "~/api/dataQueries";

export type SourceKind = SourceSummary["kind"];

export type TableFormat = Extract<SourceKind, "iceberg" | "delta">;

export type SourceGroupId =
    | "upload"
    | "folder"
    | "s3"
    | "database"
    | "lakehouse"
    | "https"
    | "route";

export type GroupId = SourceGroupId | "datasets" | "sources";

export type ItemRef =
    | { kind: "group"; id: GroupId }
    | { kind: "source"; id: number; group: SourceGroupId }
    | { kind: "folder"; id: number }
    | { kind: "dataset"; id: string };

export type SourceGroup = {
    id: SourceGroupId;
    path: string;
    label: string;
    noun: string;
    kinds: SourceKind[];
};

export const SOURCE_GROUPS: SourceGroup[] = [
    { id: "upload", path: "uploads", label: "Uploads", noun: "file", kinds: ["upload"] },
    { id: "folder", path: "folders", label: "Folders", noun: "folder", kinds: ["folder"] },
    { id: "s3", path: "s3", label: "Object storage", noun: "bucket", kinds: ["s3"] },
    {
        id: "database",
        path: "databases",
        label: "Databases",
        noun: "database",
        kinds: ["database"],
    },
    {
        id: "lakehouse",
        path: "lakehouse",
        label: "Lakehouse",
        noun: "table",
        kinds: ["iceberg", "delta"],
    },
    { id: "https", path: "https", label: "HTTPS JSON", noun: "URL", kinds: ["https"] },
    { id: "route", path: "routes", label: "Upstream routes", noun: "range", kinds: ["route"] },
];

export const TABLE_FORMATS: Record<TableFormat, { label: string; short: string }> = {
    iceberg: { label: "Iceberg", short: "Iceberg" },
    delta: { label: "Delta Lake", short: "Delta" },
};

export function tableFormat(kind: SourceKind): TableFormat | null {
    return kind === "iceberg" || kind === "delta" ? kind : null;
}

export function groupOf(kind: SourceKind): SourceGroup {
    return SOURCE_GROUPS.find((group) => group.kinds.includes(kind)) ?? SOURCE_GROUPS[0];
}

export function inGroup(source: SourceSummary, group: SourceGroup): boolean {
    return group.kinds.includes(source.kind);
}

export const DATA_PATH = "/data";

export const DATASETS_GROUP: ItemRef = { kind: "group", id: "datasets" };

export const SOURCES_GROUP: ItemRef = { kind: "group", id: "sources" };

export function sourceRef(source: { id: number; kind: SourceKind }): ItemRef {
    return { kind: "source", id: source.id, group: groupOf(source.kind).id };
}

function groupPath(id: SourceGroupId): string {
    return SOURCE_GROUPS.find((group) => group.id === id)?.path ?? id;
}

export function datasetHref(slug: string): string {
    return `${DATA_PATH}/datasets/${encodeURIComponent(slug)}`;
}

export const NEW_DATASET = "new";

export function newDatasetHref({
    sources = [],
    folder = null,
}: {
    sources?: number[];
    folder?: number | null;
} = {}): string {
    const params = new URLSearchParams();
    if (sources.length > 0) {
        params.set("source", sources.join(","));
    }
    if (folder !== null) {
        params.set("folder", String(folder));
    }
    const search = params.toString();
    return `${DATA_PATH}/datasets/${NEW_DATASET}${search ? `?${search}` : ""}`;
}

export function datasetEditHref(slug: string, focus?: "query"): string {
    return `${datasetHref(slug)}/edit${focus ? `?focus=${focus}` : ""}`;
}

export type EditPage = { kind: "new" } | { kind: "edit"; slug: string };

export function datasetVersionHref(slug: string, number: number): string {
    return `${datasetHref(slug)}/versions/${number}`;
}

export function datasetCompareHref(slug: string, from: number, to: number): string {
    return `${datasetHref(slug)}/compare/${from}...${to}`;
}

const COMPARE_RANGE = /^(\d+)\.\.\.(\d+)$/;

export function compareRangeOf(range: string | undefined): [number, number] | null {
    const found = COMPARE_RANGE.exec(range ?? "");
    return found ? [Number(found[1]), Number(found[2])] : null;
}

export function uploadHref(id: number | string): string {
    return `${DATA_PATH}/sources/${groupPath("upload")}/${id}`;
}

export function itemHref(item: ItemRef): string {
    switch (item.kind) {
        case "dataset":
            return datasetHref(item.id);
        case "folder":
            return `${DATA_PATH}/folders/${item.id}`;
        case "source":
            return `${DATA_PATH}/sources/${groupPath(item.group)}/${item.id}`;
        default:
            return item.id === "datasets" || item.id === "sources"
                ? `${DATA_PATH}/${item.id}`
                : `${DATA_PATH}/sources/${groupPath(item.id)}`;
    }
}

function segmentsOf(path: string): string[] | null {
    const prefix = `${DATA_PATH}/`;
    if (!path.startsWith(prefix)) {
        return null;
    }
    try {
        return path.slice(prefix.length).split("/").filter(Boolean).map(decodeURIComponent);
    } catch {
        return null;
    }
}

const WHOLE_NUMBER = /^\d+$/;

function parseSource(rest: string[]): ItemRef | null {
    if (rest.length === 0) {
        return SOURCES_GROUP;
    }
    const group = SOURCE_GROUPS.find((entry) => entry.path === rest[0]);
    if (!group || rest.length > 2) {
        return null;
    }
    if (rest.length === 1) {
        return { kind: "group", id: group.id };
    }
    return WHOLE_NUMBER.test(rest[1])
        ? { kind: "source", id: Number(rest[1]), group: group.id }
        : null;
}

function versionIn(rest: string[]): number | null {
    return rest.length === 3 && rest[1] === "versions" && WHOLE_NUMBER.test(rest[2])
        ? Number(rest[2])
        : null;
}

export function datasetVersionOf(path: string): number | null {
    const segments = segmentsOf(path);
    return segments && segments[0] === "datasets" ? versionIn(segments.slice(1)) : null;
}

export function editPageOf(path: string): EditPage | null {
    const segments = segmentsOf(path);
    if (!segments || segments[0] !== "datasets") {
        return null;
    }
    if (segments.length === 2 && segments[1] === NEW_DATASET) {
        return { kind: "new" };
    }
    return segments.length === 3 && segments[2] === "edit"
        ? { kind: "edit", slug: segments[1] }
        : null;
}

function wholeNumbers(values: string[]): number[] {
    return values.filter((value) => WHOLE_NUMBER.test(value)).map(Number);
}

export function newDatasetPrefill(search: string): {
    sources: number[];
    folder: number | null;
    focus: string | null;
} {
    const params = new URLSearchParams(search);
    const [folder] = wholeNumbers(params.getAll("folder"));
    const sources = params.getAll("source").flatMap((value) => value.split(","));
    return {
        sources: [...new Set(wholeNumbers(sources))],
        folder: folder ?? null,
        focus: params.get("focus"),
    };
}

export function parseItem(path: string | null | undefined): ItemRef | null {
    const segments = path ? segmentsOf(path) : null;
    if (!segments || segments.length === 0) {
        return null;
    }
    const [head, ...rest] = segments;
    if (head === "datasets") {
        if (rest.length === 0 || (rest.length === 1 && rest[0] === NEW_DATASET)) {
            return DATASETS_GROUP;
        }
        return rest.length === 1 || versionIn(rest) !== null || editPageOf(path ?? "") !== null
            ? { kind: "dataset", id: rest[0] }
            : null;
    }
    if (head === "folders") {
        return rest.length === 1 && WHOLE_NUMBER.test(rest[0])
            ? { kind: "folder", id: Number(rest[0]) }
            : null;
    }
    return head === "sources" ? parseSource(rest) : null;
}

function haystack(parts: (string | null | undefined)[]): string {
    return parts.filter(Boolean).join("\n").toLowerCase();
}

export function sourceText(source: SourceSummary): string {
    const format = tableFormat(source.kind);
    return haystack([
        format ? TABLE_FORMATS[format].label : null,
        source.name,
        source.filename,
        source.table,
        source.path,
        source.query,
        source.connection,
        source.description,
        ...source.tags,
        ...source.columns.map((column) => column.name),
    ]);
}

export function datasetText(dataset: DatasetSummary): string {
    return haystack([
        dataset.name,
        dataset.slug,
        dataset.description,
        ...dataset.tags,
        dataset.mapping.input_column,
        dataset.mapping.label_column,
        ...dataset.sources.map((source) => source.table),
        ...dataset.columns.map((column) => column.name),
    ]);
}

export function usesSource(dataset: DatasetSummary, sourceId: number): boolean {
    return dataset.sources.some((source) => source.id === sourceId);
}

export function stem(filename: string): string {
    const dot = filename.lastIndexOf(".");
    return (dot > 0 ? filename.slice(0, dot) : filename).replaceAll(/[_-]+/g, " ").trim();
}

export function plural(count: number, noun: string): string {
    return `${count.toLocaleString()} ${noun}${count === 1 ? "" : "s"}`;
}

export type FolderIndex = {
    byId: Map<number, DatasetFolder>;
    folders: Map<number | null, DatasetFolder[]>;
    datasets: Map<number | null, DatasetSummary[]>;
};

function byName(a: { name: string }, b: { name: string }): number {
    return a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true });
}

function grouped<T>(items: T[], key: (item: T) => number | null): Map<number | null, T[]> {
    const groups = new Map<number | null, T[]>();
    for (const item of items) {
        const at = key(item);
        groups.set(at, [...(groups.get(at) ?? []), item]);
    }
    return groups;
}

export function folderIndex(folders: DatasetFolder[], datasets: DatasetSummary[]): FolderIndex {
    const byId = new Map(folders.map((folder) => [folder.id, folder]));
    const known = (id: number | null | undefined) => (id != null && byId.has(id) ? id : null);
    return {
        byId,
        folders: grouped([...folders].sort(byName), (folder) => known(folder.parent_id)),
        datasets: grouped([...datasets].sort(byName), (dataset) => known(dataset.folder_id)),
    };
}

export function folderTrail(index: FolderIndex, id: number | null): DatasetFolder[] {
    const trail: DatasetFolder[] = [];
    for (let at = id; at !== null; ) {
        const folder = index.byId.get(at);
        if (!folder || trail.includes(folder)) {
            break;
        }
        trail.unshift(folder);
        at = folder.parent_id;
    }
    return trail;
}

export function folderPath(index: FolderIndex, id: number | null): string {
    return ["Datasets", ...folderTrail(index, id).map((folder) => folder.name)].join(" / ");
}

export function insideFolder(index: FolderIndex, id: number): number[] {
    const below = (index.folders.get(id) ?? []).map((folder) => folder.id);
    return [id, ...below.flatMap((child) => insideFolder(index, child))];
}

export function datasetsInside(index: FolderIndex, id: number | null): DatasetSummary[] {
    const ids = id === null ? [null, ...index.byId.keys()] : insideFolder(index, id);
    return ids.flatMap((at) => index.datasets.get(at) ?? []);
}

export function sameName(first: string, second: string): boolean {
    return first.trim().toLocaleLowerCase() === second.trim().toLocaleLowerCase();
}

const DATA_SUFFIX = /\.(csv|tsv|json|jsonl|ndjson|parquet)$/i;

export function freeName(name: string, taken: string[]): string {
    if (!taken.some((item) => sameName(item, name))) {
        return name;
    }
    const suffix = name.match(DATA_SUFFIX)?.[0] ?? "";
    const ending = suffix.length < name.length ? suffix : "";
    const base = name.slice(0, name.length - ending.length).replace(/ \(\d+\)$/, "");
    for (let number = 2; ; number++) {
        const candidate = `${base} (${number})${ending}`;
        if (!taken.some((item) => sameName(item, candidate))) {
            return candidate;
        }
    }
}

export function siblingNamed(
    index: FolderIndex,
    parentId: number | null,
    name: string,
    except?: number,
): DatasetFolder | undefined {
    return (index.folders.get(parentId) ?? []).find(
        (folder) => folder.id !== except && sameName(folder.name, name),
    );
}

export function datasetsIn(datasets: DatasetSummary[], folderId: number | null): DatasetSummary[] {
    return datasets.filter((dataset) => (dataset.folder_id ?? null) === folderId);
}

export function datasetNamed(
    siblings: DatasetSummary[],
    name: string,
    except?: string,
): DatasetSummary | undefined {
    return siblings.find((dataset) => dataset.slug !== except && sameName(dataset.name, name));
}

export function freeDatasetName(siblings: DatasetSummary[], name: string): string {
    return freeName(
        name,
        siblings.map((dataset) => dataset.name),
    );
}

export function datasetNameProblem(
    siblings: DatasetSummary[],
    name: string,
    except?: string,
): string | null {
    const taken = name.trim() ? datasetNamed(siblings, name, except) : undefined;
    return taken ? `There is already a dataset called ${taken.name} here` : null;
}

export function sourceNamed(
    sources: SourceSummary[],
    name: string,
    except?: number,
): SourceSummary | undefined {
    return sources.find((source) => source.id !== except && sameName(source.name, name));
}

export function sourceNameProblem(
    sources: SourceSummary[],
    name: string,
    except?: number,
): string | null {
    const taken = name.trim() ? sourceNamed(sources, name, except) : undefined;
    return taken ? `There is already a source called ${taken.name}` : null;
}
