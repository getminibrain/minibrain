import { IconAlertTriangle, IconFiles } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import { DataGrid, FileTypeIcon, SearchInput } from "obp-ui";
import { type ReactNode, useState } from "react";
import type { ModelRow } from "~/api/client";
import {
    type IndexDocumentInfo,
    type IndexInfo,
    syncing,
    useIndexDocuments,
} from "~/api/indexQueries";
import { SectionError } from "~/components/ErrorState";
import { PanelSection } from "~/components/Section";
import { When } from "~/components/When";
import { count } from "~/lib/format";
import { Clipped } from "../facts";
import { Readers } from "./shared";

function documentColumns(sources: Map<string, string>): ColumnDef<IndexDocumentInfo, unknown>[] {
    return [
        {
            id: "title",
            header: "Document",
            meta: { description: "The document's title and where it was read from." },
            enableHiding: false,
            accessorFn: (document) => document.title.toLowerCase(),
            cell: ({ row }) => (
                <span className="flex min-w-0 items-center gap-3">
                    <FileTypeIcon name={row.original.location} className="size-5 shrink-0" />
                    <span className="flex min-w-0 flex-col">
                        <span className="truncate font-medium">{row.original.title}</span>
                        <span className="truncate font-mono text-sm text-muted-foreground">
                            {row.original.location}
                        </span>
                    </span>
                </span>
            ),
        },
        {
            id: "source",
            header: "Source",
            meta: { description: "The source the document came from." },
            accessorFn: (document) => sources.get(document.source) ?? document.source,
            cell: ({ getValue }) => (
                <Clipped text={String(getValue())} className="block max-w-72" />
            ),
        },
        {
            id: "access",
            header: "Access",
            meta: {
                description:
                    "The access groups that read this document; Everyone when it has none.",
            },
            accessorFn: (document) => document.access_groups.join(", "),
            cell: ({ row }) => <Readers groups={row.original.access_groups} />,
        },
        {
            id: "pages",
            header: "Pages",
            meta: { description: "A PDF's page count; empty for other documents." },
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
            meta: {
                description:
                    "Pieces of about 1,200 characters the document was split into for search.",
            },
            accessorFn: (document) => document.chunks,
            cell: ({ row }) => <span className="tabular-nums">{count(row.original.chunks)}</span>,
        },
        {
            id: "synced",
            header: "Synced",
            meta: { description: "When the document was last read into the index." },
            accessorFn: (document) => document.synced_at,
            cell: ({ row }) => <When value={row.original.synced_at} />,
        },
    ];
}

function Problems({ index }: { index: IndexInfo }) {
    if (index.problems.length === 0) {
        return null;
    }
    const heading =
        index.problems.length === 1
            ? "1 document could not be read"
            : `${count(index.problems.length)} documents could not be read`;
    return (
        <div className="flex flex-col rounded-xl border bg-card">
            <h3 className="flex items-center gap-2 border-b px-4 py-2.5 font-medium">
                <IconAlertTriangle aria-hidden="true" className="size-4 text-warning" />
                {heading}
                <span className="text-sm font-normal text-muted-foreground">
                    The rest of the sync went on without them.
                </span>
            </h3>
            <ul className="flex flex-col divide-y">
                {index.problems.map((problem) => (
                    <li
                        key={`${problem.source}:${problem.document}:${problem.problem}`}
                        className="grid grid-cols-[minmax(0,20rem)_minmax(0,1fr)] items-center gap-x-4 px-4 py-2"
                    >
                        <span className="flex min-w-0 items-center gap-2">
                            <FileTypeIcon name={problem.document} className="size-4 shrink-0" />
                            <span className="truncate font-mono text-sm">
                                {problem.document || "Source"}
                            </span>
                        </span>
                        <span className="text-sm text-muted-foreground">{problem.problem}</span>
                    </li>
                ))}
            </ul>
        </div>
    );
}

function documentsLine(index: IndexInfo): ReactNode {
    if (syncing(index)) {
        return "Syncing; the list fills in as it reads.";
    }
    if (!index.synced_at) {
        return "Read at the first sync.";
    }
    return (
        <span>
            {`${count(index.documents)} as of the last sync, `}
            <When value={index.synced_at} />
        </span>
    );
}

export function DocumentsSection({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const [search, setSearch] = useState("");
    const documents = useIndexDocuments(row.key, search, index);
    const sources = new Map(index.sources.map((source) => [source.id, source.label]));
    return (
        <PanelSection
            icon={IconFiles}
            title="Documents"
            description={documentsLine(index)}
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
            <Problems index={index} />
            <DataGrid
                columns={documentColumns(sources)}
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
                    ) : index.sources.length === 0 ? (
                        "No documents yet. Add a source, then sync."
                    ) : (
                        "No documents yet. Sync the index to read its sources."
                    )
                }
            />
        </PanelSection>
    );
}
