import {
    IconAdjustments,
    IconBooks,
    IconDeviceFloppy,
    IconFiles,
    IconPlus,
    IconRefresh,
    IconSearch,
    IconTrash,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Busy,
    Button,
    DataGrid,
    Input,
    Link,
    NumberField,
    SearchInput,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type FormEvent, useEffect, useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import {
    type IndexDocumentInfo,
    type IndexHit,
    type IndexInfo,
    type IndexSourceInfo,
    RETRIEVAL_HINTS,
    RETRIEVAL_LABELS,
    type RetrievalMode,
    indexKeys,
    syncing,
    useIndex,
    useIndexDocuments,
} from "~/api/indexQueries";
import { SectionError } from "~/components/ErrorState";
import { type Fact, Facts } from "~/components/Facts";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import {
    ErrorLine,
    PanelColumns,
    PanelSection,
    PanelSections,
    SkeletonPanel,
} from "~/components/Section";
import { SkeletonFacts, SkeletonRows } from "~/components/Skeletons";
import { When } from "~/components/When";
import { labelList } from "~/components/keys/KeyDialog";
import { useCan } from "~/lib/access";
import { placeOf } from "~/lib/citations";
import { count } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { ReadLink } from "~/pages/models/AddModelSummary";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { AddSourceDialog } from "./addSource";

const KIND_LABELS: Record<IndexSourceInfo["kind"], string> = {
    files: "Uploaded files",
    folder: "Server folder",
    bucket: "Object storage",
    table: "Table",
};

const MODES: RetrievalMode[] = ["off", "on", "required"];

function Labels({ labels }: { labels: string[] }) {
    if (labels.length === 0) {
        return <span className="text-muted-foreground">Everyone</span>;
    }
    return (
        <span className="flex flex-wrap gap-1">
            {labels.map((label) => (
                <Badge key={label} variant="outline">
                    {label}
                </Badge>
            ))}
        </span>
    );
}

function useIndexChange(slug: string) {
    const client = useQueryClient();
    return async (index: IndexInfo) => {
        client.setQueryData(indexKeys.index(slug), index);
        await client.invalidateQueries({ queryKey: indexKeys.documents(slug) });
        await client.invalidateQueries({ queryKey: ["jobs"] });
    };
}

function syncLine(index: IndexInfo) {
    if (index.waiting) {
        return index.waiting;
    }
    if (index.job && (index.job.status === "queued" || index.job.status === "running")) {
        return (
            <Link href={jobPageHref(index.job.id)} className="text-primary hover:underline">
                {index.job.status === "queued" ? "Sync queued" : "Syncing…"}
            </Link>
        );
    }
    if (!index.synced_at) {
        return <span className="text-muted-foreground">Never synced</span>;
    }
    return (
        <span className="flex items-center gap-2">
            <When value={index.synced_at} />
            {index.job && (
                <Link
                    href={jobPageHref(index.job.id)}
                    className="text-sm text-primary hover:underline"
                >
                    Job {index.job.id}
                </Link>
            )}
        </span>
    );
}

function downloadsEmbedder(index: IndexInfo, admin: boolean): boolean {
    return admin && index.embedder.state === "missing" && Boolean(index.embedder.license_name);
}

function embedderLine(index: IndexInfo, admin: boolean) {
    const states = { ready: "Installed", pending: "Downloading", missing: "Not on this install" };
    const { license_name: licence, license_url: url } = index.embedder;
    return (
        <span className="flex flex-col gap-1">
            <span className="flex flex-wrap items-center gap-2">
                {index.embedder.name}
                {index.embedder.state !== "ready" && (
                    <Badge variant={index.embedder.state === "pending" ? "info" : "warning"}>
                        {states[index.embedder.state]}
                    </Badge>
                )}
            </span>
            {downloadsEmbedder(index, admin) && (
                <span className="text-sm text-muted-foreground">
                    {`Sync downloads it first, under the ${licence}. Syncing accepts that licence for this install. `}
                    {url && <ReadLink href={url} />}
                </span>
            )}
        </span>
    );
}

function StatusSection({
    row,
    index,
    onAdd,
}: { row: ModelRow; index: IndexInfo; onAdd: () => void }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const sync = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/index/sync", {
                    params: { path: { name: row.key } },
                    body: { accept_license: downloadsEmbedder(index, can.admin) },
                }),
            ),
        onSuccess: changed,
    });
    const facts: Fact[] = [
        ["Retrieval", RETRIEVAL_LABELS[index.retrieval], RETRIEVAL_HINTS[index.retrieval]],
        [
            "Documents",
            <span key="documents" className="tabular-nums">
                {count(index.documents)}
            </span>,
        ],
        [
            "Chunks",
            <span key="chunks" className="tabular-nums">
                {count(index.chunks)}
            </span>,
        ],
        ["Last sync", syncLine(index)],
        ["Embedding model", embedderLine(index, can.admin)],
    ];
    return (
        <PanelSection
            icon={IconBooks}
            title="Index"
            description="The documents this model answers from, with citations."
            actions={
                can.build && (
                    <>
                        <Button variant="outline" size="sm" onClick={onAdd}>
                            <IconPlus aria-hidden="true" />
                            Add source
                        </Button>
                        <Button
                            size="sm"
                            disabled={index.sources.length === 0}
                            loading={sync.isPending || syncing(index)}
                            onClick={() => sync.mutate()}
                        >
                            <IconRefresh aria-hidden="true" />
                            Sync
                        </Button>
                    </>
                )
            }
        >
            <div className="flex flex-col gap-4">
                <Facts items={facts} />
                {index.changed && !syncing(index) && (
                    <p className="text-sm text-warning">
                        Sources or settings changed since the last sync.
                    </p>
                )}
                {index.sync_error && <p className="text-sm text-destructive">{index.sync_error}</p>}
                <ErrorLine error={sync.error} />
            </div>
        </PanelSection>
    );
}

function SettingsSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const [mode, setMode] = useState<RetrievalMode>(index.retrieval);
    const [topK, setTopK] = useState(index.top_k);
    const [budget, setBudget] = useState(index.context_tokens);
    const [embedder, setEmbedder] = useState(index.embedder.key);
    useEffect(() => {
        setMode(index.retrieval);
        setTopK(index.top_k);
        setBudget(index.context_tokens);
        setEmbedder(index.embedder.key);
    }, [index.retrieval, index.top_k, index.context_tokens, index.embedder.key]);
    const save = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/index", {
                    params: { path: { name: row.key } },
                    body: { retrieval: mode, top_k: topK, context_tokens: budget, embedder },
                }),
            ),
        onSuccess: changed,
    });
    const dirty =
        mode !== index.retrieval ||
        topK !== index.top_k ||
        budget !== index.context_tokens ||
        embedder !== index.embedder.key;
    const choices = index.embedder.choices.some((item) => item.key === index.embedder.key)
        ? index.embedder.choices
        : [{ key: index.embedder.key, name: index.embedder.name }, ...index.embedder.choices];
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    return (
        <PanelSection
            icon={IconAdjustments}
            title="How it answers"
            description="What each request gets from the index."
        >
            <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                <FormRows labels="narrow">
                    <FormRow id="index-mode" label="Retrieval" tip={RETRIEVAL_HINTS[mode]}>
                        <Select
                            value={mode}
                            disabled={!can.build}
                            onValueChange={(next) =>
                                setMode(MODES.find((item) => item === next) ?? "on")
                            }
                        >
                            <SelectTrigger id="index-mode" className="w-48">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                                {MODES.map((item) => (
                                    <SelectItem key={item} value={item}>
                                        {RETRIEVAL_LABELS[item]}
                                    </SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                    </FormRow>
                    <FormRow id="index-top-k" label="Chunks" tip="The most chunks a request gets.">
                        <NumberField
                            id="index-top-k"
                            min={1}
                            max={20}
                            value={topK}
                            disabled={!can.build}
                            onValueChange={(value) => setTopK(value ?? index.top_k)}
                        />
                    </FormRow>
                    <FormRow
                        id="index-budget"
                        label="Token budget"
                        tip="The most tokens the chunks may take together; a chunk that does not fit is skipped for a smaller one."
                    >
                        <NumberField
                            id="index-budget"
                            min={100}
                            max={32000}
                            step={100}
                            value={budget}
                            disabled={!can.build}
                            onValueChange={(value) => setBudget(value ?? index.context_tokens)}
                        />
                    </FormRow>
                    <FormRow
                        id="index-embedder"
                        label="Embedding model"
                        tip="Runs on this install's CPU to embed documents and questions. A new one re-embeds every document on the next sync."
                    >
                        <Select
                            value={embedder}
                            disabled={!can.build}
                            onValueChange={(next) => setEmbedder(String(next))}
                        >
                            <SelectTrigger id="index-embedder" className="w-72">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                                {choices.map((item) => (
                                    <SelectItem key={item.key} value={item.key}>
                                        {item.name}
                                    </SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                    </FormRow>
                </FormRows>
                <ErrorLine error={save.error} />
                {can.build && (
                    <div>
                        <Button type="submit" size="sm" disabled={!dirty} loading={save.isPending}>
                            <IconDeviceFloppy aria-hidden="true" />
                            Save
                        </Button>
                    </div>
                )}
            </form>
        </PanelSection>
    );
}

function sourceColumns(): ColumnDef<IndexSourceInfo, unknown>[] {
    return [
        {
            id: "where",
            header: "Where",
            enableHiding: false,
            accessorFn: (source) => source.label,
            cell: ({ row }) => (
                <span className="flex min-w-0 flex-col">
                    <span
                        className={
                            row.original.kind === "files" ? "truncate" : "truncate font-mono"
                        }
                    >
                        {row.original.label}
                    </span>
                    {(row.original.files ?? []).length > 0 && (
                        <span className="truncate text-sm text-muted-foreground">
                            {(row.original.files ?? []).map((file) => file.name).join(", ")}
                        </span>
                    )}
                </span>
            ),
        },
        {
            id: "kind",
            header: "Kind",
            accessorFn: (source) => KIND_LABELS[source.kind],
        },
        {
            id: "labels",
            header: "Who may read it",
            accessorFn: (source) => source.labels.join(", "),
            cell: ({ row }) => <Labels labels={row.original.labels} />,
        },
        {
            id: "documents",
            header: "Documents",
            accessorFn: (source) => source.documents,
            cell: ({ row }) => (
                <span className="tabular-nums">{count(row.original.documents)}</span>
            ),
        },
    ];
}

function SourcesSection({
    row,
    index,
    onAdd,
}: { row: ModelRow; index: IndexInfo; onAdd: () => void }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const ask = (source: IndexSourceInfo) =>
        setConfirmation({
            title: `Remove ${source.label}?`,
            description:
                "Its documents leave the index on the next sync. Uploaded files are deleted.",
            confirmLabel: "Remove source",
            destructive: true,
            run: async () =>
                changed(
                    await unwrap(
                        api.DELETE("/api/models/{name}/index/sources/{source_id}", {
                            params: { path: { name: row.key, source_id: source.id } },
                        }),
                    ),
                ),
        });
    return (
        <PanelSection icon={IconFiles} title="Sources" bare>
            <DataGrid
                columns={sourceColumns()}
                rows={index.sources}
                getRowId={(source) => source.id}
                rowLabel={(source) => `Source ${source.label}`}
                rowActions={
                    can.build
                        ? (source) => (
                              <Tooltip>
                                  <TooltipTrigger asChild>
                                      <Button
                                          variant="ghost"
                                          size="icon"
                                          aria-label={`Remove ${source.label}`}
                                          onClick={() => ask(source)}
                                      >
                                          <IconTrash aria-hidden="true" />
                                      </Button>
                                  </TooltipTrigger>
                                  <TooltipContent>Remove</TooltipContent>
                              </Tooltip>
                          )
                        : undefined
                }
                empty={
                    can.build ? (
                        <span className="flex flex-col items-start gap-3">
                            No sources yet. Add files, a server folder, a bucket or a table, then
                            sync.
                            <Button variant="outline" size="sm" onClick={onAdd}>
                                <IconPlus aria-hidden="true" />
                                Add source
                            </Button>
                        </span>
                    ) : (
                        "No sources yet."
                    )
                }
            />
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </PanelSection>
    );
}

function Hit({ hit, number }: { hit: IndexHit; number: number }) {
    return (
        <li className="flex flex-col gap-1 border-t pt-3 first:border-t-0 first:pt-0">
            <span className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-medium">
                    {`[${number}] ${hit.title}`}
                    <span className="ml-2 font-mono text-sm text-muted-foreground">
                        {placeOf(hit.location, hit.page)}
                    </span>
                </span>
                <span className="text-sm tabular-nums text-muted-foreground">{`score ${hit.score.toFixed(2)}`}</span>
            </span>
            <p className="line-clamp-3 text-sm text-muted-foreground">{hit.text}</p>
        </li>
    );
}

function SearchSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const [query, setQuery] = useState("");
    const [groups, setGroups] = useState("");
    const search = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/index/search", {
                    params: { path: { name: row.key } },
                    body: { query, groups: groups.trim() ? labelList(groups) : null },
                }),
            ),
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (query.trim()) {
            search.mutate();
        }
    };
    const ready = index.synced_at !== null && index.retrieval !== "off";
    return (
        <PanelSection
            icon={IconSearch}
            title="Try a search"
            description="The chunks a question gets, ranked by meaning and by words."
        >
            <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                <FormRows labels="narrow">
                    <FormRow id="index-query" label="Question">
                        <FormControl width="full">
                            <Input
                                id="index-query"
                                value={query}
                                onChange={(event) => setQuery(event.target.value)}
                                placeholder="How many days of leave do staff get?"
                                disabled={!ready}
                            />
                        </FormControl>
                    </FormRow>
                    <FormRow
                        id="index-groups"
                        label="As groups"
                        tip="Search as someone in these groups. Leave it empty to search every document."
                    >
                        <FormControl width="text">
                            <Input
                                id="index-groups"
                                value={groups}
                                onChange={(event) => setGroups(event.target.value)}
                                placeholder="Every document"
                                disabled={!ready}
                            />
                        </FormControl>
                    </FormRow>
                </FormRows>
                <div>
                    <Button
                        type="submit"
                        size="sm"
                        variant="outline"
                        disabled={!ready || !query.trim()}
                        loading={search.isPending}
                    >
                        <IconSearch aria-hidden="true" />
                        Search
                    </Button>
                </div>
                <ErrorLine error={search.error} />
                {!ready && (
                    <p className="text-sm text-muted-foreground">
                        Turn retrieval on and sync to search.
                    </p>
                )}
                {search.data &&
                    (search.data.hits.length ? (
                        <ol className="flex flex-col gap-3">
                            {search.data.hits.map((hit, position) => (
                                <Hit key={hit.chunk} hit={hit} number={position + 1} />
                            ))}
                        </ol>
                    ) : (
                        <p className="text-muted-foreground">
                            No chunk matches, or none is open to these groups.
                        </p>
                    ))}
            </form>
        </PanelSection>
    );
}

function documentColumns(): ColumnDef<IndexDocumentInfo, unknown>[] {
    return [
        {
            id: "title",
            header: "Document",
            enableHiding: false,
            accessorFn: (document) => document.title.toLowerCase(),
            cell: ({ row }) => (
                <span className="flex min-w-0 flex-col">
                    <span className="truncate font-medium">{row.original.title}</span>
                    <span className="truncate font-mono text-sm text-muted-foreground">
                        {row.original.location}
                    </span>
                </span>
            ),
        },
        {
            id: "labels",
            header: "Who may read it",
            accessorFn: (document) => document.labels.join(", "),
            cell: ({ row }) => <Labels labels={row.original.labels} />,
        },
        {
            id: "pages",
            header: "Pages",
            accessorFn: (document) => document.pages ?? -1,
            cell: ({ row }) => (
                <span className="tabular-nums">
                    {row.original.pages == null ? "–" : count(row.original.pages)}
                </span>
            ),
        },
        {
            id: "chunks",
            header: "Chunks",
            accessorFn: (document) => document.chunks,
            cell: ({ row }) => <span className="tabular-nums">{count(row.original.chunks)}</span>,
        },
        {
            id: "synced",
            header: "Synced",
            accessorFn: (document) => document.synced_at,
            cell: ({ row }) => <When value={row.original.synced_at} />,
        },
    ];
}

function DocumentsSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const [search, setSearch] = useState("");
    const documents = useIndexDocuments(row.key, search, index.documents > 0);
    return (
        <PanelSection
            icon={IconFiles}
            title="Documents"
            description="Most recently synced first."
            actions={
                index.documents > 0 && (
                    <SearchInput
                        aria-label="Search documents"
                        placeholder="Search by title, location or source"
                        value={search}
                        onValueChange={setSearch}
                        className="w-72"
                    />
                )
            }
            bare
        >
            <DataGrid
                columns={documentColumns()}
                rows={documents.rows}
                loading={documents.isLoading}
                loadingLabel="Loading documents"
                sortable={false}
                hasMore={documents.hasMore}
                loadingMore={documents.loadingMore}
                onLoadMore={documents.loadMore}
                total={documents.total}
                getRowId={(document) => String(document.id)}
                rowLabel={(document) => `Document ${document.title}`}
                empty={
                    documents.error ? (
                        <SectionError error={documents.error} retry={documents.retry} />
                    ) : documents.searched ? (
                        `No document matches “${documents.searched}”.`
                    ) : (
                        "No documents yet. Sync the index to read its sources."
                    )
                }
            />
            {index.problems.length > 0 && (
                <div className="flex flex-col gap-2">
                    <h3 className="font-medium">
                        {index.problems.length === 1
                            ? "1 document could not be read"
                            : `${count(index.problems.length)} documents could not be read`}
                    </h3>
                    <ul className="flex flex-col divide-y rounded-md border">
                        {index.problems.map((problem) => (
                            <li
                                key={`${problem.source}:${problem.document}:${problem.problem}`}
                                className="grid grid-cols-[minmax(0,16rem)_minmax(0,1fr)] gap-x-4 px-3 py-2"
                            >
                                <span className="truncate font-mono text-sm">
                                    {problem.document || "Source"}
                                </span>
                                <span className="text-sm text-muted-foreground">
                                    {problem.problem}
                                </span>
                            </li>
                        ))}
                    </ul>
                </div>
            )}
        </PanelSection>
    );
}

export function IndexTab({ row }: { row: ModelRow }) {
    const can = useCan();
    const index = useIndex(row.key);
    const [adding, setAdding] = useState(false);
    if (index.error && !index.data) {
        return <SectionError error={index.error} retry={index.refetch} />;
    }
    if (!index.data) {
        return (
            <Busy label="Loading the index">
                <PanelSections>
                    <PanelColumns>
                        <SkeletonPanel>
                            <SkeletonFacts rows={5} />
                        </SkeletonPanel>
                        <SkeletonPanel>
                            <SkeletonFacts rows={5} />
                        </SkeletonPanel>
                    </PanelColumns>
                    <SkeletonPanel flush>
                        <SkeletonRows rows={4} lines={2} columns={["icon", "fill", "w-24"]} />
                    </SkeletonPanel>
                </PanelSections>
            </Busy>
        );
    }
    return (
        <PanelSections>
            <PanelColumns>
                <StatusSection row={row} index={index.data} onAdd={() => setAdding(true)} />
                <SettingsSection row={row} index={index.data} />
            </PanelColumns>
            <SourcesSection row={row} index={index.data} onAdd={() => setAdding(true)} />
            {can.build && (
                <PanelColumns>
                    <SearchSection row={row} index={index.data} />
                </PanelColumns>
            )}
            {can.build && <DocumentsSection row={row} index={index.data} />}
            <AddSourceDialog slug={row.key} open={adding} onOpenChange={setAdding} />
        </PanelSections>
    );
}
