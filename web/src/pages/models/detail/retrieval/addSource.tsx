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
    Input,
    PickSelect,
    SegmentedTabs,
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
import { type IndexInfo, type IndexSourceCreate, indexKeys } from "~/api/indexQueries";
import { useSourceStats, useSources } from "~/api/queries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { labelList } from "~/components/keys/KeyDialog";

type Kind = "files" | "folder" | "bucket" | "table" | "demo";
type DemoDocuments = NonNullable<IndexInfo["demo_documents"]>;

const KINDS: { key: Kind; label: string }[] = [
    { key: "files", label: "Upload files" },
    { key: "folder", label: "Server folder" },
    { key: "bucket", label: "Object storage" },
    { key: "table", label: "Table" },
];
const DEMO_KIND: { key: Kind; label: string } = { key: "demo", label: "Demo documents" };

const DESCRIPTIONS: Record<Exclude<Kind, "demo">, string> = {
    files: "Text, Markdown, reStructuredText or HTML files up to 5 MB each, or PDF and Word (.docx) files up to 15 MB and 2,000 pages, stored on this install. Scanned PDFs need OCR first.",
    folder: "Every text, Markdown, reStructuredText, HTML, PDF and Word (.docx) file under a folder the Folder sources policy allows, read in place on each sync.",
    bucket: "Every text, Markdown, reStructuredText, HTML, PDF and Word (.docx) object under an s3:// path, read through a connection on each sync.",
    table: "One document a row from a data source: a text column, and optionally a title, a key that names the row and its access labels.",
};

const DOCUMENT_TYPES = ".txt,.md,.markdown,.rst,.html,.htm,.pdf,.docx";
const NONE = "none";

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

function TableFields({
    sourceId,
    columns,
    onSource,
    onColumn,
}: {
    sourceId: number | null;
    columns: Record<string, string>;
    onSource: (id: number) => void;
    onColumn: (role: string, column: string) => void;
}) {
    const sources = useSources();
    const stats = useSourceStats(sourceId ?? 0);
    const names = sourceId ? (stats.data?.columns ?? []).map((column) => column.name) : [];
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
                            onColumn("text", "");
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
                    <FormRow id="index-text" label="Text" detail="Each row's document">
                        <ColumnSelect
                            id="index-text"
                            value={columns.text || stats.data?.suggested_input || ""}
                            columns={names}
                            optional={false}
                            onChange={(column) => onColumn("text", column)}
                        />
                    </FormRow>
                    <FormRow id="index-title" label="Title" detail="Shown in citations">
                        <ColumnSelect
                            id="index-title"
                            value={columns.title}
                            columns={names}
                            optional
                            onChange={(column) => onColumn("title", column)}
                        />
                    </FormRow>
                    <FormRow id="index-key" label="Key" detail="Names the row, so edits replace it">
                        <ColumnSelect
                            id="index-key"
                            value={columns.key}
                            columns={names}
                            optional
                            onChange={(column) => onColumn("key", column)}
                        />
                    </FormRow>
                    <FormRow
                        id="index-access"
                        label="Access"
                        detail="Labels per row, comma separated"
                    >
                        <ColumnSelect
                            id="index-access"
                            value={columns.access}
                            columns={names}
                            optional
                            onChange={(column) => onColumn("access", column)}
                        />
                    </FormRow>
                </>
            )}
        </>
    );
}

function demoDescription(demo: DemoDocuments): string {
    return `${demo.name}: ${demo.description} Added as a table source, one document a file, titled by its heading.`;
}

export function AddSourceDialog({
    slug,
    index,
    open,
    onOpenChange,
}: {
    slug: string;
    index: IndexInfo;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const client = useQueryClient();
    const toast = useToast();
    const connections = useConnections();
    const demo = index.demo_documents ?? null;
    const [picked, setPicked] = useState<Kind | null>(null);
    const kind: Kind =
        picked === "demo" && !demo
            ? "files"
            : (picked ?? (demo && index.sources.length === 0 ? "demo" : "files"));
    const [files, setFiles] = useState<File[]>([]);
    const [path, setPath] = useState("");
    const [connection, setConnection] = useState("");
    const [sourceId, setSourceId] = useState<number | null>(null);
    const [columns, setColumns] = useState<Record<string, string>>({});
    const [labels, setLabels] = useState("");
    const stats = useSourceStats(sourceId ?? 0);
    const buckets = (connections.data ?? []).filter((item) => item.kind === "s3");
    const textColumn = columns.text || stats.data?.suggested_input || "";
    const close = () => {
        onOpenChange(false);
        setPicked(null);
        setFiles([]);
        setPath("");
        setConnection("");
        setSourceId(null);
        setColumns({});
        setLabels("");
        add.reset();
    };
    const add = useMutation({
        mutationFn: async () => {
            if (kind === "files") {
                return uploadDocuments(slug, files, labels);
            }
            if (kind === "demo") {
                return unwrap(
                    api.POST("/api/models/{name}/index/demo-documents", {
                        params: { path: { name: slug } },
                    }),
                );
            }
            const body: IndexSourceCreate = {
                kind,
                labels: labelList(labels),
                ...(kind === "folder" ? { path } : {}),
                ...(kind === "bucket" ? { path, connection_id: Number(connection) } : {}),
                ...(kind === "table"
                    ? {
                          source_id: sourceId,
                          text: textColumn,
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
        onSuccess: async (index) => {
            client.setQueryData(indexKeys.index(slug), index);
            await client.invalidateQueries({ queryKey: indexKeys.documents(slug) });
            close();
            toast({
                title: "Source added",
                description: "Sync the index to read it.",
                tone: "success",
            });
        },
    });
    const ready =
        kind === "demo" ||
        (kind === "files" && files.length > 0) ||
        (kind === "folder" && path.trim() !== "") ||
        (kind === "bucket" && path.trim() !== "" && connection !== "") ||
        (kind === "table" && sourceId !== null && textColumn !== "");
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (ready) {
            add.mutate();
        }
    };
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                    <DialogHeader>
                        <DialogTitle>Add a source</DialogTitle>
                        <DialogDescription>
                            {kind === "demo" && demo
                                ? demoDescription(demo)
                                : DESCRIPTIONS[kind === "demo" ? "files" : kind]}
                        </DialogDescription>
                    </DialogHeader>
                    <SegmentedTabs
                        tabs={demo ? [DEMO_KIND, ...KINDS] : KINDS}
                        active={kind}
                        onSelect={(next) => setPicked(next as Kind)}
                    />
                    {kind !== "demo" && (
                        <FormRows labels="narrow">
                            {kind === "files" && (
                                <FormRow label="Files" align="start">
                                    <FormControl width="full">
                                        <DropZone
                                            accept={DOCUMENT_TYPES}
                                            multiple
                                            onFiles={(found) => setFiles([...found])}
                                            title={
                                                files.length
                                                    ? files.map((file) => file.name).join(", ")
                                                    : "Drop documents here"
                                            }
                                            description={
                                                files.length
                                                    ? undefined
                                                    : "or choose them from this computer"
                                            }
                                        />
                                    </FormControl>
                                </FormRow>
                            )}
                            {kind === "folder" && (
                                <FormRow id="index-folder" label="Folder">
                                    <FormControl width="full">
                                        <Input
                                            id="index-folder"
                                            value={path}
                                            onChange={(event) => setPath(event.target.value)}
                                            placeholder="/srv/handbook"
                                            className="font-mono"
                                        />
                                    </FormControl>
                                </FormRow>
                            )}
                            {kind === "bucket" && (
                                <>
                                    <FormRow id="index-connection" label="Connection">
                                        <FormControl width="full">
                                            <Select
                                                value={connection}
                                                onValueChange={(next) =>
                                                    setConnection(String(next))
                                                }
                                            >
                                                <SelectTrigger
                                                    id="index-connection"
                                                    className="w-full"
                                                >
                                                    <SelectValue
                                                        placeholder={
                                                            buckets.length
                                                                ? "Pick a connection"
                                                                : "No S3 connection yet"
                                                        }
                                                    />
                                                </SelectTrigger>
                                                <SelectContent>
                                                    {buckets.map((item) => (
                                                        <SelectItem
                                                            key={item.id}
                                                            value={String(item.id)}
                                                        >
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
                                                onChange={(event) => setPath(event.target.value)}
                                                placeholder="s3://docs/handbook/"
                                                className="font-mono"
                                            />
                                        </FormControl>
                                    </FormRow>
                                </>
                            )}
                            {kind === "table" && (
                                <TableFields
                                    sourceId={sourceId}
                                    columns={columns}
                                    onSource={setSourceId}
                                    onColumn={(role, column) =>
                                        setColumns((current) => ({ ...current, [role]: column }))
                                    }
                                />
                            )}
                            <FormRow
                                id="index-labels"
                                label="Access labels"
                                tip="Every document from this source is hidden from callers that hold none of these labels. Leave it empty for documents every caller of the model may read."
                            >
                                <FormControl width="full">
                                    <ChipInput
                                        id="index-labels"
                                        className="max-h-32"
                                        value={labelList(labels)}
                                        onValueChange={(next) => setLabels(next.join(", "))}
                                        placeholder="Type a label, then Enter"
                                    />
                                </FormControl>
                            </FormRow>
                        </FormRows>
                    )}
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
