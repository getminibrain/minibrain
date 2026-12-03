import { useMutation } from "@tanstack/react-query";
import {
    Button,
    CodeBlock,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    EmptyState,
    Input,
    Label,
    Link,
    RadioGroup,
    RadioGroupItem,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Textarea,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type DatasetSummary,
    type SourceAdded,
    type SourceSummary,
    api,
    unwrap,
} from "~/api/client";
import {
    type ConnectionInfo,
    EXTENSIONS_FOR,
    KIND_LABELS,
    missingExtensions,
    useConnectionTables,
    useConnections,
    useExtensions,
} from "~/api/connectionQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, Stat } from "~/components/Section";
import { StatusText } from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { bytes } from "~/lib/time";
import { FORMAT_LABELS } from "./Folders";
import { usesSource } from "./catalogue";
import { useDataRefresh, useSourceNameProblem } from "./parts";

type ConnectedKind = "s3" | "database";

const CONNECTION_KINDS: Record<ConnectedKind, ConnectionInfo["kind"][]> = {
    s3: ["s3"],
    database: ["postgres", "mysql"],
};

type GroupText = { title: string; body: string; choice: string; noun: string };

const GROUPS: Record<ConnectedKind, GroupText> = {
    s3: {
        title: "Object storage",
        body: "Objects in a bucket, read in place as one table: every Parquet, CSV or JSON file a path or pattern matches. Changes are tracked by each object's ETag and size.",
        choice: "Object storage",
        noun: "path",
    },
    database: {
        title: "Databases",
        body: "A PostgreSQL or MySQL table, or one read-only query, read in place through a connection. Nothing is ever written back.",
        choice: "Database",
        noun: "table",
    },
};

const S3_FORMATS = [
    { value: "auto", label: "From the path, or the most common" },
    { value: ".parquet", label: "Parquet" },
    { value: ".csv", label: "CSV" },
    { value: ".tsv", label: "TSV" },
    { value: ".json", label: "JSON" },
    { value: ".jsonl", label: "JSON Lines" },
] as const;

type S3Format = Exclude<(typeof S3_FORMATS)[number]["value"], "auto">;

export function usable(
    connections: ConnectionInfo[] | undefined,
    kind: ConnectedKind,
): ConnectionInfo[] {
    return (connections ?? []).filter((item) => CONNECTION_KINDS[kind].includes(item.kind));
}

export function ConnectionPicker({
    id,
    options,
    value,
    onChange,
}: {
    id: string;
    options: ConnectionInfo[];
    value: number | null;
    onChange: (value: number) => void;
}) {
    const chosen = options.find((item) => item.id === value);
    return (
        <FormRow id={id} label="Connection" align="start">
            <FormControl width="full">
                <Select
                    value={value === null ? "" : String(value)}
                    onValueChange={(next) => onChange(Number(next))}
                >
                    <SelectTrigger id={id} className="w-full">
                        <SelectValue placeholder="Pick a connection" />
                    </SelectTrigger>
                    <SelectContent>
                        {options.map((item) => (
                            <SelectItem
                                key={item.id}
                                value={String(item.id)}
                                description={`${KIND_LABELS[item.kind]} · ${item.summary}`}
                            >
                                {item.name}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
                {chosen?.problem && (
                    <StatusText tone="destructive" className="whitespace-normal">
                        {chosen.problem}
                    </StatusText>
                )}
            </FormControl>
        </FormRow>
    );
}

export function ExtensionWarning({ needed }: { needed: string[] }) {
    const extensions = useExtensions();
    const missing = missingExtensions(extensions.data, needed);
    if (missing.length === 0) {
        return null;
    }
    return (
        <StatusText tone="warning" className="whitespace-normal">
            <span>
                {`The DuckDB ${missing.join(", ")} extension${missing.length === 1 ? " is" : "s are"} not installed on this server. An admin installs ${missing.length === 1 ? "it" : "them"} offline; see `}
                <Link href="/settings/connections" className="text-primary hover:underline">
                    Settings, Connections
                </Link>
                .
            </span>
        </StatusText>
    );
}

export function AddDialog({
    open,
    title,
    description,
    pending,
    ready,
    submitLabel,
    error,
    onOpenChange,
    onSubmit,
    notice,
    children,
}: {
    open: boolean;
    title: string;
    description: string;
    pending: boolean;
    ready: boolean;
    submitLabel: string;
    error: unknown;
    onOpenChange: (open: boolean) => void;
    onSubmit: () => void;
    notice?: ReactNode;
    children: ReactNode;
}) {
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-lg">
                <form
                    className="contents"
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (ready && !pending) {
                            onSubmit();
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>{title}</DialogTitle>
                        <DialogDescription>{description}</DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">{children}</FormRows>
                    {notice}
                    <ErrorLine error={error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button type="submit" disabled={!ready} loading={pending}>
                            {submitLabel}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function useAddSource(
    request: () => Promise<SourceAdded>,
    onAdded: (source: SourceAdded) => void,
    onOpenChange: (open: boolean) => void,
) {
    const refresh = useDataRefresh();
    return useMutation({
        mutationFn: request,
        onSuccess: async (source: SourceAdded) => {
            await refresh();
            onOpenChange(false);
            onAdded(source);
        },
    });
}

export function NameField({
    value,
    problem,
    onChange,
}: { value: string; problem: string | null; onChange: (value: string) => void }) {
    return (
        <FormRow id="connected-name" label="Name" align="start">
            <FormControl
                width="full"
                hint="Taken from the path or table if empty; a taken one gets a number."
                error={problem}
            >
                <Input
                    id="connected-name"
                    value={value}
                    maxLength={120}
                    aria-invalid={problem ? true : undefined}
                    onChange={(event) => onChange(event.target.value)}
                />
            </FormControl>
        </FormRow>
    );
}

export function firstId(options: ConnectionInfo[]): number | null {
    return options[0]?.id ?? null;
}

export function AddS3Dialog({
    open,
    onOpenChange,
    onAdded,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onAdded: (source: SourceAdded) => void;
}) {
    const connections = useConnections();
    const options = usable(connections.data, "s3");
    const [connection, setConnection] = useState<number | null>(null);
    const [path, setPath] = useState("");
    const [format, setFormat] = useState<S3Format | "auto">("auto");
    const [name, setName] = useState("");
    const chosen = connection ?? firstId(options);
    const bucket = options.find((item) => item.id === chosen)?.bucket;
    const nameProblem = useSourceNameProblem(name);
    const add = useAddSource(
        () =>
            unwrap(
                api.POST("/api/sources/s3", {
                    body: {
                        connection_id: chosen ?? 0,
                        path: path.trim(),
                        format: format === "auto" ? null : format,
                        name: name.trim() || null,
                    },
                }),
            ),
        onAdded,
        onOpenChange,
    );
    return (
        <AddDialog
            open={open}
            title="Add a bucket path"
            description="minibrain lists the matching objects and reads them in place as one table each time a query runs. Nothing is copied until a dataset saves a version."
            pending={add.isPending}
            ready={chosen !== null && path.trim().startsWith("s3://") && !nameProblem}
            submitLabel="Add path"
            error={add.error}
            onOpenChange={onOpenChange}
            onSubmit={() => add.mutate()}
            notice={<ExtensionWarning needed={EXTENSIONS_FOR.s3} />}
        >
            <ConnectionPicker
                id="s3-connection"
                options={options}
                value={chosen}
                onChange={setConnection}
            />
            <FormRow id="s3-path" label="Path or pattern" align="start">
                <FormControl
                    width="full"
                    hint="A prefix reads every file of one format under it; * and ** match names."
                >
                    <Input
                        id="s3-path"
                        value={path}
                        className="font-mono"
                        placeholder={`s3://${bucket || "bucket"}/exports/*.parquet`}
                        onChange={(event) => setPath(event.target.value)}
                    />
                </FormControl>
            </FormRow>
            <FormRow id="s3-format" label="Files to read">
                <Select
                    value={format}
                    onValueChange={(next) => setFormat((next ?? "auto") as S3Format | "auto")}
                >
                    <SelectTrigger id="s3-format" className="w-full">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {S3_FORMATS.map((item) => (
                            <SelectItem key={item.value} value={item.value}>
                                {item.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </FormRow>
            <NameField value={name} problem={nameProblem} onChange={setName} />
        </AddDialog>
    );
}

export function AddDatabaseDialog({
    open,
    onOpenChange,
    onAdded,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onAdded: (source: SourceAdded) => void;
}) {
    const connections = useConnections();
    const options = usable(connections.data, "database");
    const [connection, setConnection] = useState<number | null>(null);
    const [mode, setMode] = useState<"table" | "query">("table");
    const [table, setTable] = useState("");
    const [query, setQuery] = useState("");
    const [changeColumn, setChangeColumn] = useState("");
    const [name, setName] = useState("");
    const chosen = connection ?? firstId(options);
    const picked = options.find((item) => item.id === chosen);
    const tables = useConnectionTables(
        open && mode === "table" && !picked?.problem ? chosen : null,
    );
    const add = useAddSource(
        () =>
            unwrap(
                api.POST("/api/sources/database", {
                    body: {
                        connection_id: chosen ?? 0,
                        table: mode === "table" ? table.trim() : null,
                        query: mode === "query" ? query : null,
                        change_column: changeColumn.trim() || null,
                        name: name.trim() || null,
                    },
                }),
            ),
        onAdded,
        onOpenChange,
    );
    const nameProblem = useSourceNameProblem(name);
    const ready =
        chosen !== null &&
        !nameProblem &&
        (mode === "table" ? Boolean(table.trim()) : Boolean(query.trim()));
    return (
        <AddDialog
            open={open}
            title="Add a database table or query"
            description="Read in place through the connection, with read-only access and the 30 second query limit. Nothing is ever written to the database."
            pending={add.isPending}
            ready={ready}
            submitLabel="Add source"
            error={add.error}
            onOpenChange={onOpenChange}
            onSubmit={() => add.mutate()}
            notice={
                <ExtensionWarning
                    needed={
                        picked?.kind === "mysql" ? EXTENSIONS_FOR.mysql : EXTENSIONS_FOR.postgres
                    }
                />
            }
        >
            <ConnectionPicker
                id="database-connection"
                options={options}
                value={chosen}
                onChange={setConnection}
            />
            <FormRow
                id={mode === "table" ? "database-table" : "database-query"}
                label={mode === "table" ? "Table" : "Query"}
                align="start"
            >
                <FormControl
                    width="full"
                    hint={
                        mode === "query"
                            ? "One SELECT or WITH query in the database's own SQL."
                            : tables.data
                              ? `${count(tables.data.tables.length)} tables and views visible to this user.`
                              : "name or schema.name"
                    }
                >
                    <RadioGroup
                        value={mode}
                        onValueChange={(next) => setMode(next === "query" ? "query" : "table")}
                        className="flex min-h-8 flex-wrap items-center gap-4"
                        aria-label="Read"
                    >
                        <Label className="flex items-center gap-2 font-normal">
                            <RadioGroupItem value="table" />A table
                        </Label>
                        <Label className="flex items-center gap-2 font-normal">
                            <RadioGroupItem value="query" />A query
                        </Label>
                    </RadioGroup>
                    {mode === "table" ? (
                        <>
                            <Input
                                id="database-table"
                                value={table}
                                list="database-tables"
                                className="font-mono"
                                placeholder="public.tickets"
                                onChange={(event) => setTable(event.target.value)}
                            />
                            <datalist id="database-tables">
                                {(tables.data?.tables ?? []).map((item) => (
                                    <option key={item} value={item} />
                                ))}
                            </datalist>
                            <ErrorLine error={tables.error} onRetry={tables.refetch} />
                        </>
                    ) : (
                        <Textarea
                            id="database-query"
                            value={query}
                            rows={5}
                            className="font-mono"
                            placeholder="SELECT subject, body, category FROM tickets WHERE closed"
                            onChange={(event) => setQuery(event.target.value)}
                        />
                    )}
                </FormControl>
            </FormRow>
            <FormRow id="database-change-column" label="Updated-at column" align="start">
                <FormControl
                    width="full"
                    hint="Optional. With it, minibrain tells when the data changed; without it, every read counts as new data."
                >
                    <Input
                        id="database-change-column"
                        value={changeColumn}
                        className="font-mono"
                        placeholder="updated_at"
                        onChange={(event) => setChangeColumn(event.target.value)}
                    />
                </FormControl>
            </FormRow>
            <NameField value={name} problem={nameProblem} onChange={setName} />
        </AddDialog>
    );
}

export function ConnectedGroup({
    kind,
    sources,
    datasets,
    action,
}: {
    kind: ConnectedKind;
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    action?: ReactNode;
}) {
    const connections = useConnections();
    const options = usable(connections.data, kind);
    const members = sources.filter((source) => source.kind === kind);
    const built = datasets.filter((dataset) =>
        members.some((source) => usesSource(dataset, source.id)),
    );
    const group = GROUPS[kind];
    const needed =
        kind === "database"
            ? options.some((item) => item.kind === "mysql")
                ? EXTENSIONS_FOR.database
                : EXTENSIONS_FOR.postgres
            : EXTENSIONS_FOR[kind];
    return (
        <div className="flex flex-col gap-6">
            <header className="flex items-start justify-between gap-6">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h2 className="text-2xl font-semibold">{group.title}</h2>
                    <p className="text-muted-foreground">{group.body}</p>
                </div>
                {action}
            </header>
            <ErrorLine error={connections.error} onRetry={connections.refetch} />
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Sources" value={count(members.length)} />
                <Stat label="Datasets" value={count(built.length)} />
                <Stat label="Connections" value={count(options.length)} />
                {kind === "s3" && members.length > 0 && (
                    <Stat
                        label="Size"
                        value={bytes(members.reduce((sum, source) => sum + source.size, 0))}
                    />
                )}
            </div>
            <ExtensionWarning needed={needed} />
            {connections.data && options.length === 0 ? (
                <EmptyState
                    variant="panel"
                    title={
                        kind === "database"
                            ? "No database connections yet"
                            : "No object storage connections yet"
                    }
                    className="mx-0 mt-0"
                    action={
                        <Button asChild variant="outline" className="mt-3">
                            <Link href="/settings/connections">Open connections</Link>
                        </Button>
                    }
                >
                    {kind === "database"
                        ? "Add a PostgreSQL or MySQL connection under Settings, Connections, then pick a table or write a query here."
                        : "Add an S3-compatible connection under Settings, Connections: endpoint, keys and, if you like, a bucket."}
                </EmptyState>
            ) : (
                <p className="text-muted-foreground">
                    {members.length === 0
                        ? `No ${group.noun}s yet. Pick ${group.choice} under Add; each one becomes a table in dataset SQL.`
                        : "Pick a source to see its columns, rows and how its changes are tracked."}
                </p>
            )}
        </div>
    );
}

export function ConnectedFacts({ source }: { source: SourceSummary }) {
    if (source.kind !== "s3" && source.kind !== "database") {
        return null;
    }
    return (
        <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-x-3 gap-y-1.5">
            <dt className="text-muted-foreground">Connection</dt>
            <dd>
                <Link href="/settings/connections" className="text-primary hover:underline">
                    {source.connection ?? "Missing"}
                </Link>
            </dd>
            {source.query ? (
                <>
                    <dt className="text-muted-foreground">Query</dt>
                    <dd>
                        <CodeBlock
                            code={source.query}
                            language="sql"
                            copyLabel="Copy the query"
                            wrap
                        />
                    </dd>
                </>
            ) : (
                <>
                    <dt className="text-muted-foreground">
                        {source.kind === "database" ? "Table" : "Path"}
                    </dt>
                    <dd className="font-mono break-all">{source.path}</dd>
                </>
            )}
            {source.kind === "s3" && source.format && (
                <>
                    <dt className="text-muted-foreground">Format</dt>
                    <dd>{FORMAT_LABELS[source.format] ?? source.format}</dd>
                </>
            )}
            {source.change_column && (
                <>
                    <dt className="text-muted-foreground">Updated-at column</dt>
                    <dd className="font-mono">{source.change_column}</dd>
                </>
            )}
            <dt className="text-muted-foreground">Changes</dt>
            <dd>{source.fingerprint_detail ?? "Not read yet"}</dd>
            {source.fingerprint && (
                <>
                    <dt className="text-muted-foreground">Fingerprint</dt>
                    <dd className="font-mono break-all text-muted-foreground">
                        {source.fingerprint.slice(0, 16)}
                    </dd>
                </>
            )}
        </dl>
    );
}
