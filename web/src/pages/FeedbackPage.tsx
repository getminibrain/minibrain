import { IconPlayerPlay } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    CheckboxSelect,
    ClearFilters,
    DataGrid,
    FilterCount,
    Link,
    SearchInput,
    cn,
} from "obp-ui";
import { type ReactNode, useEffect, useMemo } from "react";
import {
    type FeedbackInfo,
    type FeedbackStatus,
    useFeedbackFacets,
    useFeedbackItem,
    useFeedbackList,
} from "~/api/feedbackQueries";
import { useModels } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ModelCell } from "~/components/ModelCell";
import { Muted } from "~/components/Muted";
import { PageHeader } from "~/components/PageHeader";
import { modelOption } from "~/components/PublisherLogo";
import { ErrorLine, Page } from "~/components/Section";
import { When } from "~/components/When";
import { StatusText } from "~/components/models/StatusText";
import {
    FEEDBACK_PATH,
    FEEDBACK_STATUSES,
    feedbackStatusLabel,
    feedbackStatusParam,
    feedbackStatusVariant,
    feedbackStatuses,
    fromLabel,
    shownInput,
    signalLabel,
} from "~/lib/feedback";
import { listHref, splitList, useListSearch } from "~/lib/listSearch";
import { DiffText, answerDiff } from "./feedback/AnswerDiff";
import { FeedbackReview } from "./feedback/FeedbackReview";
import { LabelRowsButton, LabellingRuns } from "./feedback/LabelRows";
import { TrainingNudges } from "./feedback/TrainingNudges";

const KEYS = ["model", "status", "assignee", "q", "item"] as const;
const ASSIGNEES = [
    { value: "me", label: "Me" },
    { value: "none", label: "No one" },
];

const STATUS_WIDTH = 264;
const LABELLING = "labelling";
const NEXT = "next";

const EMPTY: Record<FeedbackStatus, string> = {
    pending: "Nothing to review. New feedback lands here.",
    accepted: "No accepted feedback yet.",
    rejected: "No rejected feedback.",
};

function TextCell({
    text,
    wide = false,
    children,
}: { text: string; wide?: boolean; children?: ReactNode }) {
    return (
        <span
            className={cn(
                "grid",
                wide ? "grid-cols-[minmax(10rem,1fr)]" : "grid-cols-[minmax(8rem,1fr)]",
            )}
        >
            <span className="max-w-[32rem] truncate" title={text}>
                {children ?? text}
            </span>
        </span>
    );
}

function ReviewHeader({ id, back }: { id: number | null; back: string }) {
    const item = useFeedbackItem(id);
    const model = item.data?.model_name;
    return (
        <PageHeader
            title="Review feedback"
            crumbs={[{ label: "Feedback", href: back }, { label: id === null ? "Next" : `#${id}` }]}
            caption={
                model
                    ? `An answer from ${model}. Accept it, edit it or reject it.`
                    : "Accept the answer, edit it or reject it."
            }
        />
    );
}

function FeedbackStatusBadge({ item }: { item: FeedbackInfo }) {
    return (
        <Badge variant={feedbackStatusVariant(item.status)}>
            {feedbackStatusLabel(item.status)}
        </Badge>
    );
}

function StatusCell({ item }: { item: FeedbackInfo }) {
    const signal = signalLabel(item);
    return (
        <span className="flex min-w-0 items-center gap-2" title={signal ?? undefined}>
            <FeedbackStatusBadge item={item} />
            {signal && (
                <span className="min-w-0 truncate">
                    <StatusText tone={item.signal === "conflict" ? "warning" : "info"}>
                        {signal}
                    </StatusText>
                </span>
            )}
        </span>
    );
}

function AnswerCell({ item }: { item: FeedbackInfo }) {
    if (item.origin === LABELLING) {
        return <Muted>Not asked</Muted>;
    }
    if (!item.output) {
        return <Muted>Not sent</Muted>;
    }
    const parts = answerDiff(item);
    return (
        <TextCell text={item.output}>
            {parts ? <DiffText parts={parts} side="before" /> : null}
        </TextCell>
    );
}

function SuggestionCell({ item }: { item: FeedbackInfo }) {
    if (!item.suggestion) {
        return <Muted>None given</Muted>;
    }
    const parts = answerDiff(item);
    return (
        <TextCell text={item.suggestion}>
            {parts ? <DiffText parts={parts} side="after" /> : null}
        </TextCell>
    );
}

function feedbackColumns(href: (item: FeedbackInfo) => string): ColumnDef<FeedbackInfo, unknown>[] {
    return [
        {
            id: "input",
            header: "Input",
            meta: { description: "The text the model was asked; it opens the item for review." },
            enableHiding: false,
            cell: ({ row }) => (
                <Link href={href(row.original)} className="font-semibold text-foreground">
                    <TextCell text={shownInput(row.original)} wide />
                </Link>
            ),
        },
        {
            id: "answer",
            header: "Model's answer",
            meta: {
                description:
                    "What the model answered, with the words that differ from the suggested answer marked.",
            },
            cell: ({ row }) => <AnswerCell item={row.original} />,
        },
        {
            id: "suggestion",
            header: "Suggested answer",
            meta: {
                description:
                    "The correction sent with the feedback, or the model's own answer when it was marked right.",
            },
            cell: ({ row }) => <SuggestionCell item={row.original} />,
        },
        {
            id: "status",
            header: "Status",
            meta: {
                description:
                    "To review, accepted or rejected, with a note such as People disagree when it needs a person most.",
            },
            size: STATUS_WIDTH,
            enableResizing: false,
            cell: ({ row }) => <StatusCell item={row.original} />,
        },
        {
            id: "model",
            header: "Model",
            meta: { description: "The model the feedback is about." },
            cell: ({ row }) => (
                <span className="block max-w-56">
                    <ModelCell name={row.original.model_name} modelKey={row.original.model} />
                </span>
            ),
        },
        {
            id: "assignee",
            header: "Assigned to",
            meta: {
                description:
                    "Who said they are looking at it; anyone with the Builder role can still review it.",
            },
            cell: ({ row }) =>
                row.original.assignee ? (
                    <span className="block truncate">{row.original.assignee}</span>
                ) : (
                    <Muted>No one</Muted>
                ),
        },
        {
            id: "origin",
            header: "From",
            meta: {
                description:
                    "Where the feedback came from: the API, the Playground, live scoring, labelling or the golden set.",
            },
            cell: ({ row }) => fromLabel(row.original),
        },
        {
            id: "version",
            header: "Version",
            meta: { description: "The version that gave the answer." },
            cell: ({ row }) => (
                <span className="tabular-nums">
                    {row.original.version === null ? "–" : `v${row.original.version}`}
                </span>
            ),
        },
        {
            id: "received",
            header: "Received",
            meta: { description: "When the feedback arrived." },
            cell: ({ row }) => (
                <When value={row.original.created_at} className="text-muted-foreground" />
            ),
        },
    ];
}

function itemId(value: string | undefined): number | null {
    const id = Number(value);
    return value && Number.isInteger(id) && id > 0 ? id : null;
}

function NoFeedback() {
    return (
        <p className="text-muted-foreground">
            No feedback yet. Mark answers in the{" "}
            <Link href="/playground" className="text-primary hover:underline">
                Playground
            </Link>{" "}
            or send them with <span className="font-mono">POST /v1/feedback</span>.
        </p>
    );
}

export function FeedbackPage() {
    const { search, update, open } = useListSearch(FEEDBACK_PATH, KEYS);
    const owned = useModels();
    const statuses = feedbackStatuses(search.status);
    const only = statuses.length === 1 ? statuses[0] : null;
    const reviewing = only === "pending";
    const models = splitList(search.model);
    const assignees = splitList(search.assignee);
    const filter = {
        model: models,
        status: statuses,
        assignee: assignees,
        q: search.q,
    };
    const list = useFeedbackList(filter);
    const facets = useFeedbackFacets(filter);
    const everything = useFeedbackFacets({});
    const selected = itemId(search.item);
    const narrowed = models.length + assignees.length > 0 || Boolean(search.q);
    const filtering = narrowed || feedbackStatusParam(statuses) !== "";
    const columns = useMemo(
        () =>
            feedbackColumns((item) =>
                listHref(FEEDBACK_PATH, { ...search, item: String(item.id) }),
            ),
        [search],
    );
    const ids = list.rows.map((item) => item.id);
    const pending = facets.data?.statuses.pending ?? 0;
    const first = reviewing && !list.isPlaceholder ? list.rows[0] : undefined;
    const clear = () => update({ model: "", assignee: "", q: "", status: "" });
    const show = (id: number | null) =>
        id === null ? update({ item: "" }) : open({ item: String(id) });
    const reviewNext = () => open({ status: "", item: first ? String(first.id) : NEXT });
    const waiting = search.item === NEXT;
    useEffect(() => {
        if (search.item !== NEXT || !reviewing || list.isPlaceholder || list.isLoading) {
            return;
        }
        update({ item: list.rows[0] ? String(list.rows[0].id) : "" });
    }, [search.item, reviewing, list.isPlaceholder, list.isLoading, list.rows, update]);
    const modelOptions = (owned.data ?? []).map((item) =>
        modelOption({
            value: item.key,
            label: item.name,
            count: facets.data?.models[item.key] ?? 0,
        }),
    );
    const statusOptions = FEEDBACK_STATUSES.map((status) => ({
        value: status,
        label: feedbackStatusLabel(status),
        count: facets.data?.statuses[status] ?? 0,
    }));
    if (waiting) {
        return (
            <Page>
                <ReviewHeader id={null} back={listHref(FEEDBACK_PATH, { ...search, item: "" })} />
            </Page>
        );
    }
    if (selected !== null) {
        return (
            <Page>
                <ReviewHeader
                    id={selected}
                    back={listHref(FEEDBACK_PATH, { ...search, item: "" })}
                />
                <FeedbackReview
                    key={selected}
                    id={selected}
                    ids={ids}
                    total={list.total}
                    hasMore={list.hasMore}
                    loadMore={list.loadMore}
                    onOpen={show}
                />
            </Page>
        );
    }
    return (
        <Page wide>
            <PageHeader
                title="Feedback"
                caption="Answers people marked right or wrong, from the playground and the API, and rows a reference model labelled. Accepted answers join the model's next training data."
                actions={
                    <>
                        <LabelRowsButton />
                        <Button onClick={reviewNext} disabled={pending === 0}>
                            <IconPlayerPlay aria-hidden="true" />
                            Review next
                        </Button>
                    </>
                }
            />
            <LabellingRuns />
            <TrainingNudges models={models} />
            <div className="flex flex-wrap items-center gap-2">
                <SearchInput
                    aria-label="Search feedback"
                    placeholder="Search inputs, answers and comments"
                    value={search.q ?? ""}
                    onValueChange={(q) => update({ q })}
                    className="w-full min-w-48 max-w-sm flex-1"
                />
                <CheckboxSelect
                    label="Model"
                    allLabel="All models"
                    noun="models"
                    options={modelOptions}
                    value={models}
                    onValueChange={(next) => update({ model: next.join(",") })}
                />
                <CheckboxSelect
                    label="Status"
                    allLabel="Any status"
                    noun="statuses"
                    options={statusOptions}
                    value={statuses}
                    onValueChange={(next) => update({ status: feedbackStatusParam(next) })}
                />
                <CheckboxSelect
                    label="Assigned to"
                    allLabel="Anyone"
                    noun="people"
                    options={ASSIGNEES}
                    value={assignees}
                    onValueChange={(next) => update({ assignee: next.join(",") })}
                />
                <ClearFilters shown={filtering} onClear={clear} />
                <FilterCount shown={list.total} total={everything.data?.total} noun="row" />
            </div>
            {list.rows.length > 0 && <ErrorLine error={list.error} onRetry={list.retry} />}
            <DataGrid
                columns={columns}
                rows={list.rows}
                getRowId={(item) => String(item.id)}
                loading={list.isLoading}
                loadingLabel="Loading feedback"
                sortable={false}
                storageKey="minibrain.feedback.columns"
                columnPicker
                hiddenColumns={["assignee", "origin", "version", "received"]}
                hasMore={list.hasMore}
                loadingMore={list.loadingMore}
                onLoadMore={list.loadMore}
                total={list.total}
                onOpen={(item) => show(item.id)}
                rowLabel={(item) =>
                    `${shownInput(item)}, ${item.model_name}, ${feedbackStatusLabel(item.status)}`
                }
                empty={
                    list.error ? (
                        <SectionError error={list.error} retry={list.retry} />
                    ) : !narrowed && only ? (
                        <p className="text-muted-foreground">{EMPTY[only]}</p>
                    ) : !narrowed && statuses.length === 0 ? (
                        <NoFeedback />
                    ) : (
                        <p className="text-muted-foreground">No feedback matches these filters.</p>
                    )
                }
                minWidth="min-w-[880px]"
            />
        </Page>
    );
}
