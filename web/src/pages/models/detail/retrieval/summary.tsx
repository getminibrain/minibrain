import { IconBooks, IconPlus, IconRefresh, IconSearch, IconSettings } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Badge,
    Button,
    CheckboxField,
    Link,
    StatusDot,
    type StatusDotTone,
    Switch,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type ModelRow, api, unwrap } from "~/api/client";
import { type IndexInfo, type RetrievalMode, syncing } from "~/api/indexQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { DocsLink } from "~/components/DocsLink";
import { ErrorLine, PanelSection } from "~/components/Section";
import { When } from "~/components/When";
import { DOCS_URL } from "~/components/navigation";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { ReadLink } from "~/pages/models/AddModelSummary";
import { Clipped, Group, GroupColumns, Muted, Row } from "../facts";
import { downloadsEmbedder, useIndexChange } from "./shared";
import { SourceList } from "./sources";

const INDEX_DOCS = `${DOCS_URL}/build/answer#the-index`;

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
                since={status.active || status.waiting ? null : index.synced_at}
                detail={index.sync_error}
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
            {index.embedded_with && (
                <Tooltip>
                    <TooltipTrigger asChild>
                        <span className="cursor-default">
                            <Badge variant="warning">Sync to use it</Badge>
                        </span>
                    </TooltipTrigger>
                    <TooltipContent>
                        {`The documents are still embedded with ${index.embedded_with}, so search and answers use it until the next sync embeds them again.`}
                    </TooltipContent>
                </Tooltip>
            )}
        </span>
    );
}

function retrievalLine(index: IndexInfo): { title: string; detail: string } {
    if (index.retrieval === "off") {
        const documents =
            index.documents === 1 ? "its 1 document" : `its ${count(index.documents)} documents`;
        return {
            title: "Answers don't use this index",
            detail:
                index.documents > 0
                    ? `The model answers without ${documents}.`
                    : "The model answers without it.",
        };
    }
    const later = index.synced_at ? "" : " Sync to fill it.";
    if (index.retrieval === "required") {
        return {
            title: "Answers need this index",
            detail: `The model answers only when a chunk supports an answer.${later}`,
        };
    }
    return {
        title: "Answers use this index",
        detail: `Each request gets the chunks that match it best.${later}`,
    };
}

const ONLY_FROM_DOCUMENTS =
    "With no chunk that matches the question, the model replies that the documents do not answer it, without being called.";

function RetrievalSwitch({ row, index }: { row: ModelRow; index: IndexInfo }) {
    const can = useCan();
    const changed = useIndexChange(row.key);
    const change = useMutation({
        mutationFn: (retrieval: RetrievalMode) =>
            unwrap(
                api.PUT("/api/models/{name}/index", {
                    params: { path: { name: row.key } },
                    body: { retrieval },
                }),
            ),
        onSuccess: changed,
    });
    const mode = change.isPending && change.variables ? change.variables : index.retrieval;
    const on = mode !== "off";
    const line = retrievalLine({ ...index, retrieval: mode });
    return (
        <div className="flex min-w-0 flex-col gap-2 border-b px-panel py-4">
            <div className="flex min-w-0 items-center gap-3">
                {can.build && (
                    <Switch
                        id="index-retrieval"
                        checked={on}
                        disabled={change.isPending}
                        onCheckedChange={(next) => change.mutate(next ? "on" : "off")}
                        aria-describedby="index-retrieval-detail"
                    />
                )}
                <label
                    htmlFor={can.build ? "index-retrieval" : undefined}
                    className="flex min-w-0 items-center gap-2 font-medium"
                >
                    {!can.build && <StatusDot tone={on ? "success" : "muted"} />}
                    <span className={on ? "text-success" : "text-muted-foreground"}>
                        {on ? "On" : "Off"}
                    </span>
                    <span className="truncate">{line.title}</span>
                </label>
            </div>
            <p id="index-retrieval-detail" className="text-muted-foreground">
                {line.detail}
            </p>
            {can.build && on && (
                <CheckboxField
                    id="index-required"
                    checked={mode === "required"}
                    disabled={change.isPending}
                    onCheckedChange={(next) => change.mutate(next ? "required" : "on")}
                    label="Only answer from the documents"
                    description={ONLY_FROM_DOCUMENTS}
                />
            )}
            {change.error && <ErrorLine error={change.error} />}
        </div>
    );
}

function SettingsButton({ onSettings }: { onSettings: () => void }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="outline"
                    size="icon"
                    aria-label="Index settings"
                    onClick={onSettings}
                >
                    <IconSettings />
                </Button>
            </TooltipTrigger>
            <TooltipContent>Index settings: chunks, token budget, embedding model</TooltipContent>
        </Tooltip>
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
    const stale = index.changed || (!index.synced_at && index.sources.length > 0);
    const nothing = index.sources.length === 0 && index.documents === 0;
    return (
        <PanelSection
            icon={IconBooks}
            title="Index"
            description={
                <>
                    The documents this model answers from, with citations.{" "}
                    <DocsLink href={INDEX_DOCS} />
                </>
            }
            actions={
                can.build && (
                    <>
                        <SearchButton index={index} onSearch={onSearch} />
                        <SettingsButton onSettings={onSettings} />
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
            <RetrievalSwitch row={row} index={index} />
            <div className="@container flex flex-col divide-y py-1">
                <GroupColumns
                    left={
                        <>
                            <Group title="Contents">
                                <Row
                                    label="Status"
                                    tip="Up to date when the documents match the sources as of the last sync."
                                >
                                    <StatusValue index={index} />
                                </Row>
                                <Row
                                    label="Documents"
                                    tip="Files or rows read from the sources at the last sync."
                                >
                                    <DocumentsValue index={index} />
                                </Row>
                                <Row
                                    label="Chunks"
                                    tip="Each document is split into pieces of about 1,200 characters; the search ranks pieces, not whole documents."
                                >
                                    <span className="tabular-nums">{chunksText(index)}</span>
                                </Row>
                                <Row
                                    label="Last sync"
                                    tip="Nothing syncs on its own: press Sync when the documents change."
                                >
                                    <LastSync index={index} />
                                </Row>
                            </Group>
                            <Group title="Sources">
                                <SourceList row={row} index={index} />
                            </Group>
                        </>
                    }
                    right={
                        <Group title="Answers">
                            <Row
                                label="Each request gets"
                                tip="The most chunks added to a request's instructions, and the most tokens they may take together."
                            >
                                <Clipped text={requestText(index)} />
                            </Row>
                            <Row
                                label="Embedding model"
                                tip="Turns documents and questions into vectors so the search finds them by meaning as well as by words. Changing it embeds every document again at the next sync."
                            >
                                <EmbedderValue index={index} />
                            </Row>
                            <Row
                                label="Runs on"
                                tip="Embedding and search run on this install's CPU; no GPU is needed."
                            >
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
