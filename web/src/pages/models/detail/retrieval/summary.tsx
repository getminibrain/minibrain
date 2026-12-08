import { IconBooks, IconPlus, IconRefresh, IconSearch } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { Badge, Button, Link, StatusDot, type StatusDotTone } from "obp-ui";
import { type ModelRow, api, unwrap } from "~/api/client";
import { type IndexInfo, RETRIEVAL_HINTS, RETRIEVAL_LABELS, syncing } from "~/api/indexQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { ErrorLine, PanelSection } from "~/components/Section";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { ReadLink } from "~/pages/models/AddModelSummary";
import { EditButton } from "../aboutEdit";
import { Clipped, Group, GroupColumns, Muted, Row } from "../facts";
import { downloadsEmbedder, useIndexChange } from "./shared";
import { SourceList } from "./sources";

type Status = {
    tone: StatusDotTone;
    title: string;
    detail: string | null;
    active?: boolean;
    waiting?: boolean;
    progress?: number | null;
};

function statusOf(index: IndexInfo): Status {
    const job = index.job;
    if (job?.status === "running") {
        return {
            tone: "info",
            title: "Syncing",
            detail:
                job.progress === null
                    ? "Reading its sources"
                    : `${Math.round(job.progress * 100)}%`,
            active: job.progress === null,
            progress: job.progress === null ? null : job.progress * 100,
        };
    }
    if (index.waiting || job?.status === "queued") {
        return {
            tone: "info",
            title: "Sync queued",
            detail: index.waiting ?? "Waiting for a worker",
            waiting: true,
        };
    }
    if (index.sync_error) {
        return { tone: "destructive", title: "Last sync failed", detail: index.sync_error };
    }
    if (!index.synced_at) {
        return {
            tone: "muted",
            title: "Not synced",
            detail: index.sources.length ? "Sync to read its sources" : "Add a source, then sync",
        };
    }
    if (index.changed) {
        return { tone: "warning", title: "Out of date", detail: "Sync to apply the changes" };
    }
    return { tone: "success", title: "Up to date", detail: null };
}

function StatusValue({ index }: { index: IndexInfo }) {
    const status = statusOf(index);
    return (
        <span className="flex min-w-0 items-center gap-2">
            <StatusDot
                tone={status.tone}
                active={status.active}
                waiting={status.waiting}
                progress={status.progress ?? null}
            />
            <span className="shrink-0">{status.title}</span>
            {status.detail && <Clipped text={status.detail} className="text-muted-foreground" />}
        </span>
    );
}

function LastSync({ index }: { index: IndexInfo }) {
    if (!index.synced_at) {
        return <Muted>Never</Muted>;
    }
    return (
        <span className="flex min-w-0 items-center gap-2">
            <When value={index.synced_at} />
            {index.job && (
                <Link
                    href={jobPageHref(index.job.id)}
                    className="text-sm text-primary tabular-nums hover:underline"
                >
                    {`Job ${index.job.id}`}
                </Link>
            )}
        </span>
    );
}

function DocumentsValue({ index }: { index: IndexInfo }) {
    if (!index.synced_at) {
        return <Muted>Read at the first sync</Muted>;
    }
    return (
        <span className="flex min-w-0 items-center gap-2">
            <span className="tabular-nums">{count(index.documents)}</span>
            {index.problems.length > 0 && (
                <span className="text-sm text-warning tabular-nums">{`${count(index.problems.length)} not read`}</span>
            )}
            <Muted>as of the last sync</Muted>
        </span>
    );
}

function chunksText(index: IndexInfo): string {
    if (index.documents === 0) {
        return count(index.chunks);
    }
    const each = Math.max(1, Math.round(index.chunks / index.documents));
    return `${count(index.chunks)} · about ${count(each)} per document`;
}

function requestText(index: IndexInfo): string {
    if (index.retrieval === "off") {
        return "Nothing; retrieval is off";
    }
    const chunks = index.top_k === 1 ? "1 chunk" : `${count(index.top_k)} chunks`;
    return `Up to ${chunks}, ${count(index.context_tokens)} tokens`;
}

const EMBEDDER_STATES = { ready: "", pending: "Downloading", missing: "Not on this install" };

function EmbedderValue({ index }: { index: IndexInfo }) {
    const { state, name } = index.embedder;
    return (
        <span className="flex min-w-0 items-center gap-2">
            <Clipped text={name} />
            {state !== "ready" && (
                <Badge variant={state === "pending" ? "info" : "warning"}>
                    {EMBEDDER_STATES[state]}
                </Badge>
            )}
        </span>
    );
}

function SearchButton({ index, onSearch }: { index: IndexInfo; onSearch: () => void }) {
    const blocked =
        index.retrieval === "off"
            ? "Retrieval is off; turn it on in the index settings."
            : !index.synced_at
              ? "Sync the index first."
              : null;
    if (blocked) {
        return (
            <BlockedButton reason={blocked} variant="outline">
                <IconSearch aria-hidden="true" />
                Try a search
            </BlockedButton>
        );
    }
    return (
        <Button variant="outline" onClick={onSearch}>
            <IconSearch aria-hidden="true" />
            Try a search
        </Button>
    );
}

export function IndexSummary({
    row,
    index,
    onAdd,
    onSearch,
    onSettings,
}: {
    row: ModelRow;
    index: IndexInfo;
    onAdd: () => void;
    onSearch: () => void;
    onSettings: () => void;
}) {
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
    const edit = (label: string) =>
        can.build ? <EditButton label={label} onClick={onSettings} /> : undefined;
    const stale = index.changed || (!index.synced_at && index.sources.length > 0);
    const nothing = index.sources.length === 0 && index.documents === 0;
    return (
        <PanelSection
            icon={IconBooks}
            title="Index"
            description="The documents this model answers from, with citations."
            actions={
                can.build && (
                    <>
                        <SearchButton index={index} onSearch={onSearch} />
                        <Button variant="outline" onClick={onAdd}>
                            <IconPlus aria-hidden="true" />
                            Add source
                        </Button>
                        {nothing ? (
                            <BlockedButton reason="Add a source first." variant="outline">
                                <IconRefresh aria-hidden="true" />
                                Sync
                            </BlockedButton>
                        ) : (
                            <Button
                                variant={stale ? "default" : "outline"}
                                loading={sync.isPending || syncing(index)}
                                onClick={() => sync.mutate()}
                            >
                                <IconRefresh aria-hidden="true" />
                                Sync
                            </Button>
                        )}
                    </>
                )
            }
            flush
        >
            <div className="@container flex flex-col divide-y py-1">
                <GroupColumns
                    left={
                        <>
                            <Group title="Contents">
                                <Row label="Status">
                                    <StatusValue index={index} />
                                </Row>
                                <Row label="Documents">
                                    <DocumentsValue index={index} />
                                </Row>
                                <Row label="Chunks">
                                    <span className="tabular-nums">{chunksText(index)}</span>
                                </Row>
                                <Row label="Last sync">
                                    <LastSync index={index} />
                                </Row>
                            </Group>
                            <Group title="Sources">
                                <SourceList row={row} index={index} onAdd={onAdd} />
                            </Group>
                        </>
                    }
                    right={
                        <Group title="Answers">
                            <Row label="Retrieval" edit={edit("Edit retrieval")}>
                                <span className="flex min-w-0 items-center gap-2">
                                    <span className="shrink-0">
                                        {RETRIEVAL_LABELS[index.retrieval]}
                                    </span>
                                    <Clipped
                                        text={RETRIEVAL_HINTS[index.retrieval]}
                                        className="text-muted-foreground"
                                    />
                                </span>
                            </Row>
                            <Row label="Each request gets" edit={edit("Edit chunks and tokens")}>
                                <Clipped text={requestText(index)} />
                            </Row>
                            <Row label="Embedding model" edit={edit("Edit embedding model")}>
                                <EmbedderValue index={index} />
                            </Row>
                            <Row label="Runs on">
                                <Muted>This install&apos;s CPU</Muted>
                            </Row>
                            {downloadsEmbedder(index, can.admin) && (
                                <Row label="Licence">
                                    <span className="flex min-w-0 items-center gap-2">
                                        <Clipped
                                            text={`${index.embedder.license_name}; Sync downloads it and accepts it`}
                                        />
                                        {index.embedder.license_url && (
                                            <ReadLink href={index.embedder.license_url} />
                                        )}
                                    </span>
                                </Row>
                            )}
                        </Group>
                    }
                />
            </div>
            {sync.error && (
                <div className="border-t px-panel py-2">
                    <ErrorLine error={sync.error} />
                </div>
            )}
        </PanelSection>
    );
}
