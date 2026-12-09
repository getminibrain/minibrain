import { IconPlus, IconX } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    ChipInput,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropZone,
    FileName,
    FileTypeIcon,
    Input,
    Link,
    PickSelect,
    RadioCard,
    RadioCards,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    useToast,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, unwrap, uploadDocuments } from "~/api/client";
import { useConnections } from "~/api/connectionQueries";
import { useFolderRoots } from "~/api/dataQueries";
import { type IndexSourceCreate, indexKeys } from "~/api/indexQueries";
import { useSourceStats, useSources } from "~/api/queries";
import { DocsLink } from "~/components/DocsLink";
import { FormControl, FormHint, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { DOCS_URL } from "~/components/navigation";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { DATA } from "~/pages/settings/settingsIndex";
import { KIND_ICONS } from "./shared";

type Kind = "files" | "folder" | "bucket" | "table";

const CHOICES: { kind: Kind; title: string; description: string }[] = [
    { kind: "files", title: "Upload files", description: "From this computer, stored here." },
    { kind: "folder", title: "Server folder", description: "Read in place at each sync." },
    { kind: "bucket", title: "Object storage", description: "An S3 path, read at each sync." },
    { kind: "table", title: "Data source", description: "One document a row of a source on Data." },
];

const SOURCES_DOCS = `${DOCS_URL}/guides/answer#the-index`;

const FILE_LIMITS =
    "PDF, Word (.docx), Markdown, reStructuredText, HTML or text. PDF and Word up to 15 MB and 2,000 pages, the rest up to 5 MB. Scanned PDFs need OCR first.";
const DOCUMENT_TYPES = ".txt,.md,.markdown,.rst,.html,.htm,.pdf,.docx";
const NONE = "none";
const TITLE_NAMES = ["title", "name", "heading", "subject"];
const KEY_NAMES = ["id", "key", "slug", "path", "file", "url"];
const ACCESS_NAMES = ["access_groups", "groups", "access", "group"];

function guess(columns: string[], names: string[], skip: string): string {
    return (
        names
            .map((name) => columns.find((column) => column.toLowerCase() === name))
            .find((column) => column !== undefined && column !== skip) ?? ""
    );
}

function ColumnSelect({
    id,
    value,
    columns,
    optional,
    onChange,
}: {
    id: string;
    value: string;
    columns: string[];
    optional: boolean;
    onChange: (value: string) => void;
}) {
    return (
        <Select
            value={value || NONE}
            onValueChange={(next) => onChange(next === NONE ? "" : String(next))}
        >
            <SelectTrigger id={id} className="w-64">
                <SelectValue placeholder="Pick a column" />
            </SelectTrigger>
            <SelectContent>
                {optional && <SelectItem value={NONE}>None</SelectItem>}
                {columns.map((column) => (
                    <SelectItem key={column} value={column}>
                        {column}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

type Role = "text" | "title" | "key" | "access";
type Columns = Partial<Record<Role, string>>;

function guessed(names: string[], suggested: string | null | undefined): Record<Role, string> {
    const text = suggested ?? names[0] ?? "";
    return {
        text,
        title: guess(names, TITLE_NAMES, text),
        key: guess(names, KEY_NAMES, text),
        access: guess(names, ACCESS_NAMES, text),
    };
}

function useColumns(sourceId: number | null, chosen: Columns): Record<Role, string> {
    const stats = useSourceStats(sourceId ?? 0);
    const names = sourceId ? (stats.data?.columns ?? []).map((column) => column.name) : [];
    const fallback = guessed(names, stats.data?.suggested_input);
    return {
        text: chosen.text ?? fallback.text,
        title: chosen.title ?? fallback.title,
        key: chosen.key ?? fallback.key,
        access: chosen.access ?? fallback.access,
    };
}

function TableFields({
    sourceId,
    chosen,
    onSource,
    onChosen,
}: {
    sourceId: number | null;
    chosen: Columns;
    onSource: (id: number) => void;
    onChosen: (columns: Columns) => void;
}) {
    const sources = useSources();
    const stats = useSourceStats(sourceId ?? 0);
    const names = sourceId ? (stats.data?.columns ?? []).map((column) => column.name) : [];
    const columns = useColumns(sourceId, chosen);
    const set = (role: Role) => (column: string) => onChosen({ ...chosen, [role]: column });
    if (sources.data && sources.data.length === 0) {
        return (
            <FormRow label="Data source">
                <FormHint>
                    No source yet.{" "}
                    <Link href="/data" className="text-primary hover:underline">
                        Add one on Data
                    </Link>
                </FormHint>
            </FormRow>
        );
    }
    return (
        <>
            <FormRow id="index-table" label="Data source">
                <FormControl width="short">
                    <PickSelect
                        id="index-table"
                        value={sourceId ? String(sourceId) : null}
                        placeholder="Pick a source"
                        onChange={(next) => {
                            onSource(Number(next));
                            onChosen({});
                        }}
                        options={(sources.data ?? []).map((source) => ({
                            value: String(source.id),
                            label: source.name,
                        }))}
                    />
                </FormControl>
            </FormRow>
            {sourceId !== null && (
                <>
                    <FormRow id="index-text" label="Text" tip="Each row's document.">
                        <ColumnSelect
                            id="index-text"
                            value={columns.text}
                            columns={names}
                            optional={false}
                            onChange={set("text")}
                        />
                    </FormRow>
                    <FormRow id="index-title" label="Title" tip="Shown in citations.">
                        <ColumnSelect
                            id="index-title"
                            value={columns.title}
                            columns={names}
                            optional
                            onChange={set("title")}
                        />
                    </FormRow>
                    <FormRow
                        id="index-key"
                        label="Key"
                        tip="Names each row, so an edited row replaces its document."
                    >
                        <ColumnSelect
                            id="index-key"
                            value={columns.key}
                            columns={names}
                            optional
                            onChange={set("key")}
                        />
                    </FormRow>
                    <FormRow
                        id="index-access"
                        label="Access column"
                        tip="Each row's access groups, separated by commas."
                    >
                        <ColumnSelect
                            id="index-access"
                            value={columns.access}
                            columns={names}
                            optional
                            onChange={set("access")}
                        />
                    </FormRow>
                </>
            )}
        </>
    );
}

function FolderField({
    path,
    allowed,
    loaded,
    onPath,
}: {
    path: string;
    allowed: string[];
    loaded: boolean;
    onPath: (path: string) => void;
}) {
    const can = useCan();
    if (loaded && allowed.length === 0) {
        return (
            <FormRow label="Folder">
                <FormHint>
                    No folder is allowed yet.{" "}
                    {can.admin ? (
                        <Link
                            href={settingsHref(
                                SETTINGS_PATHS.data,
                                DATA.folders.settings.dataFolders.anchor,
                            )}
                            className="text-primary hover:underline"
                        >
                            Add one under Folder sources
                        </Link>
                    ) : (
                        "An admin adds one under Settings, Data, Folder sources."
                    )}
                </FormHint>
            </FormRow>
        );
    }
    return (
        <FormRow
            id="index-folder"
            label="Folder"
            tip={`A folder inside ${allowed.join(", ") || "an allowed folder"}.`}
        >
            <FormControl width="full">
                <Input
                    id="index-folder"
                    value={path}
                    onChange={(event) => onPath(event.target.value)}
                    placeholder={allowed[0] ?? "/srv/handbook"}
                    className="font-mono"
                />
            </FormControl>
        </FormRow>
    );
}

type Bucket = { id: number; name: string };

function BucketFields({
    buckets,
    loaded,
    connection,
    path,
    onConnection,
    onPath,
}: {
    buckets: Bucket[];
    loaded: boolean;
    connection: string;
    path: string;
    onConnection: (id: string) => void;
    onPath: (path: string) => void;
}) {
    const can = useCan();
    if (loaded && buckets.length === 0) {
        return (
            <FormRow label="Connection">
                <FormHint>
                    No S3 connection yet.{" "}
                    {can.admin ? (
                        <Link
                            href={SETTINGS_PATHS.connections}
                            className="text-primary hover:underline"
                        >
                            Add one under Connections
                        </Link>
                    ) : (
                        "An admin adds one under Settings, Connections."
                    )}
                </FormHint>
            </FormRow>
        );
    }
    return (
        <>
            <FormRow id="index-connection" label="Connection">
                <FormControl width="full">
                    <Select value={connection} onValueChange={(next) => onConnection(String(next))}>
                        <SelectTrigger id="index-connection" className="w-full">
                            <SelectValue placeholder="Pick a connection" />
                        </SelectTrigger>
                        <SelectContent>
                            {buckets.map((item) => (
                                <SelectItem key={item.id} value={String(item.id)}>
                                    {item.name}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                </FormControl>
            </FormRow>
            <FormRow id="index-path" label="Path">
                <FormControl width="full">
                    <Input
                        id="index-path"
                        value={path}
                        onChange={(event) => onPath(event.target.value)}
                        placeholder="s3://docs/handbook/"
                        className="font-mono"
                    />
                </FormControl>
            </FormRow>
        </>
    );
}

function FilesField({ files, onFiles }: { files: File[]; onFiles: (files: File[]) => void }) {
    return (
        <FormRow label="Files" align="start" tip={FILE_LIMITS}>
            <FormControl width="full">
                <DropZone
                    accept={DOCUMENT_TYPES}
                    multiple
                    onFiles={(found) => onFiles([...files, ...found])}
                    title={files.length ? `${count(files.length)} picked` : "Drop documents here"}
                    description={
                        files.length
                            ? "Drop more, or choose them"
                            : "PDF, Word, Markdown, HTML or text"
                    }
                />
                {files.length > 0 && (
                    <ul className="flex max-h-32 flex-col overflow-y-auto">
                        {files.map((file, position) => (
                            <li
                                key={`${file.name}:${position}`}
                                className="flex min-h-7 min-w-0 items-center gap-2"
                            >
                                <FileTypeIcon name={file.name} className="size-4 shrink-0" />
                                <FileName name={file.name} className="min-w-0 flex-1 truncate" />
                                <Button
                                    type="button"
                                    variant="ghost"
                                    size="icon-sm"
                                    aria-label={`Remove ${file.name}`}
                                    onClick={() =>
                                        onFiles(files.filter((_, at) => at !== position))
                                    }
                                >
                                    <IconX />
                                </Button>
                            </li>
                        ))}
                    </ul>
                )}
            </FormControl>
        </FormRow>
    );
}

type Counts = { folders: number | null; buckets: number | null; sources: number | null };

function missingFor(kind: Kind, counts: Counts): string | null {
    if (kind === "folder" && counts.folders === 0) {
        return "No folder is allowed yet.";
    }
    if (kind === "bucket" && counts.buckets === 0) {
        return "No S3 connection yet.";
    }
    if (kind === "table" && counts.sources === 0) {
        return "No source on Data yet.";
    }
    return null;
}

export function AddSourceDialog({
    slug,
    open,
    onOpenChange,
}: {
    slug: string;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const client = useQueryClient();
    const toast = useToast();
    const roots = useFolderRoots();
    const connections = useConnections();
    const allowed = roots.data?.roots ?? [];
    const buckets = (connections.data ?? []).filter((item) => item.kind === "s3");
    const sources = useSources();
    const [kind, setKind] = useState<Kind>("files");
    const [files, setFiles] = useState<File[]>([]);
    const [folder, setFolder] = useState("");
    const [bucketPath, setBucketPath] = useState("s3://");
    const [connection, setConnection] = useState("");
    const [sourceId, setSourceId] = useState<number | null>(null);
    const [chosen, setChosen] = useState<Columns>({});
    const [groups, setGroups] = useState<string[]>([]);
    const columns = useColumns(sourceId, chosen);
    const close = () => {
        onOpenChange(false);
        setKind("files");
        setFiles([]);
        setFolder("");
        setBucketPath("s3://");
        setConnection("");
        setSourceId(null);
        setChosen({});
        setGroups([]);
        add.reset();
    };
    const add = useMutation({
        mutationFn: async () => {
            if (kind === "files") {
                return uploadDocuments(slug, files, groups);
            }
            const body: IndexSourceCreate = {
                kind,
                access_groups: groups,
                ...(kind === "folder" ? { path: folder.trim() || allowed[0] } : {}),
                ...(kind === "bucket"
                    ? { path: bucketPath, connection_id: Number(connection) }
                    : {}),
                ...(kind === "table"
                    ? {
                          source_id: sourceId,
                          text: columns.text,
                          title: columns.title || null,
                          key: columns.key || null,
                          access: columns.access || null,
                      }
                    : {}),
            };
            return unwrap(
                api.POST("/api/models/{name}/index/sources", {
                    params: { path: { name: slug } },
                    body,
                }),
            );
        },
        onSuccess: async (next) => {
            client.setQueryData(indexKeys.index(slug), next);
            await client.invalidateQueries({ queryKey: indexKeys.documents(slug) });
            close();
            toast({ title: "Source added", description: "Sync to read it.", tone: "success" });
        },
    });
    const ready =
        (kind === "files" && files.length > 0) ||
        (kind === "folder" && (folder.trim() !== "" || allowed.length > 0)) ||
        (kind === "bucket" && bucketPath.trim().length > 5 && connection !== "") ||
        (kind === "table" && sourceId !== null && columns.text !== "");
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (ready) {
            add.mutate();
        }
    };
    const pick = (next: Kind) => {
        setKind(next);
        if (next === "bucket" && !connection && buckets.length === 1 && buckets[0]) {
            setConnection(String(buckets[0].id));
        }
        add.reset();
    };
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form onSubmit={submit} className="contents" noValidate>
                    <DialogHeader>
                        <DialogTitle>Add a source</DialogTitle>
                        <DialogDescription>
                            Where the index reads documents from. <DocsLink href={SOURCES_DOCS} />
                        </DialogDescription>
                    </DialogHeader>
                    <RadioCards
                        aria-label="Source"
                        value={kind}
                        onValueChange={(next) => pick(String(next) as Kind)}
                    >
                        {CHOICES.map((choice) => {
                            const Icon = KIND_ICONS[choice.kind];
                            const missing = missingFor(choice.kind, {
                                folders: roots.data ? allowed.length : null,
                                buckets: connections.data ? buckets.length : null,
                                sources: sources.data ? sources.data.length : null,
                            });
                            return (
                                <RadioCard
                                    key={choice.kind}
                                    value={choice.kind}
                                    icon={<Icon />}
                                    title={choice.title}
                                    description={
                                        missing ? (
                                            <span className="text-warning">{missing}</span>
                                        ) : (
                                            choice.description
                                        )
                                    }
                                />
                            );
                        })}
                    </RadioCards>
                    <div className="min-h-48">
                        <FormRows labels="narrow">
                            {kind === "files" && <FilesField files={files} onFiles={setFiles} />}
                            {kind === "folder" && (
                                <FolderField
                                    path={folder}
                                    allowed={allowed}
                                    loaded={Boolean(roots.data)}
                                    onPath={setFolder}
                                />
                            )}
                            {kind === "bucket" && (
                                <BucketFields
                                    buckets={buckets}
                                    loaded={Boolean(connections.data)}
                                    connection={connection}
                                    path={bucketPath}
                                    onConnection={setConnection}
                                    onPath={setBucketPath}
                                />
                            )}
                            {kind === "table" && (
                                <TableFields
                                    sourceId={sourceId}
                                    chosen={chosen}
                                    onSource={setSourceId}
                                    onChosen={setChosen}
                                />
                            )}
                            <FormRow
                                id="index-groups"
                                label="Access groups"
                                tip="Only callers in one of these groups read its documents. Empty: everyone who may call the model."
                            >
                                <FormControl width="full">
                                    <ChipInput
                                        id="index-groups"
                                        className="max-h-24"
                                        value={groups}
                                        onValueChange={setGroups}
                                        placeholder="Everyone"
                                    />
                                </FormControl>
                            </FormRow>
                        </FormRows>
                    </div>
                    <ErrorLine error={add.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button type="submit" disabled={!ready} loading={add.isPending}>
                            <IconPlus aria-hidden="true" />
                            Add source
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
