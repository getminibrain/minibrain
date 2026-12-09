import { IconThumbDown, IconThumbUp } from "@tabler/icons-react";
import {
    Badge,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    Link,
} from "obp-ui";
import type { ReactNode } from "react";
import {
    type RequestDetail,
    type RequestFeedback,
    type RequestRow,
    useRequestDetail,
} from "~/api/requestQueries";
import { CopyButton } from "~/components/CopyButton";
import { SectionError } from "~/components/ErrorState";
import { Facts } from "~/components/Facts";
import { ModelName } from "~/components/ModelName";
import { ErrorLine } from "~/components/Section";
import { SkeletonBar, SkeletonFacts } from "~/components/Skeletons";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import {
    feedbackHref,
    feedbackStatusLabel,
    feedbackStatusVariant,
    originLabel,
    ratingLabel,
} from "~/lib/feedback";
import { count, milliseconds } from "~/lib/format";
import { REQUEST_BODIES_ID, deploymentPageHref } from "~/lib/modelLinks";
import {
    REQUEST_KINDS,
    REQUEST_LOGS_SETTINGS_PATH,
    STATUS_CLASSES,
    STATUS_TONES,
    apiName,
    modelLabel,
} from "~/lib/requests";
import { exactTime, relativeTime } from "~/lib/time";

function Block({ label, children }: { label: string; children: ReactNode }) {
    return (
        <section className="flex flex-col gap-2">
            <h3 className="font-medium">{label}</h3>
            {children}
        </section>
    );
}

function Text({ children }: { children: string }) {
    return (
        <p className="max-h-60 overflow-y-auto rounded-md border p-3 text-base whitespace-pre-wrap break-words">
            {children}
        </p>
    );
}

function Note({ children }: { children: ReactNode }) {
    return <p className="text-muted-foreground">{children}</p>;
}

function RequestLogsLink() {
    const can = useCan();
    if (!can.admin) {
        return <>Settings, Request logs</>;
    }
    return (
        <Link href={REQUEST_LOGS_SETTINGS_PATH} className="text-primary hover:underline">
            Settings, Request logs
        </Link>
    );
}

function NotKept({ detail }: { detail: RequestDetail }) {
    const can = useCan();
    if (detail.body === "missing") {
        return (
            <Note>
                Not kept for this request: it did not get an answer, or it came before this model
                kept inputs and answers.
            </Note>
        );
    }
    if (detail.body_locked) {
        return (
            <Note>
                Not kept for this model: Request inputs and answers is off for every model under{" "}
                <RequestLogsLink />.
            </Note>
        );
    }
    if (detail.deleted) {
        return <Note>Not kept for this model, which has since been deleted.</Note>;
    }
    if (!detail.custom) {
        return (
            <Note>
                Not kept for this model. Base models follow Request inputs and answers under{" "}
                <RequestLogsLink />.
            </Note>
        );
    }
    if (!can.build) {
        return (
            <Note>
                Not kept for this model. A Builder can turn on Keep request inputs and answers in
                its Settings.
            </Note>
        );
    }
    return (
        <Note>
            {"Not kept for this model. Turn on "}
            <Link
                href={`${deploymentPageHref(detail.model_key)}#${REQUEST_BODIES_ID}`}
                className="text-primary hover:underline"
            >
                Keep request inputs and answers
            </Link>
            {" in its Settings to keep them with each request log."}
        </Note>
    );
}

function Bodies({ detail }: { detail: RequestDetail }) {
    if (detail.body === "hidden") {
        return (
            <Block label="Input and answer">
                <Note>Inputs and answers are kept, but seeing them needs the Builder role.</Note>
            </Block>
        );
    }
    if (detail.body === "off" || detail.body === "missing") {
        return (
            <Block label="Input and answer">
                <NotKept detail={detail} />
            </Block>
        );
    }
    return (
        <>
            <Block label="Input, the last user message">
                {detail.input ? <Text>{detail.input}</Text> : <Note>Empty</Note>}
            </Block>
            <Block label="Answer">
                {detail.output ? <Text>{detail.output}</Text> : <Note>Empty</Note>}
            </Block>
        </>
    );
}

function FeedbackItem({ item, linked }: { item: RequestFeedback; linked: boolean }) {
    const Icon = item.rating === "up" ? IconThumbUp : IconThumbDown;
    const extra = [
        item.correction ? `Right answer: ${item.correction}` : null,
        item.comment ? `Comment: ${item.comment}` : null,
    ].filter(Boolean);
    return (
        <li className="flex flex-col gap-1 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
                <Badge variant={item.rating === "up" ? "success" : "warning"}>
                    <Icon aria-hidden="true" />
                    {ratingLabel(item.rating)}
                </Badge>
                <Badge variant={feedbackStatusVariant(item.status)}>
                    {feedbackStatusLabel(item.status)}
                </Badge>
                <span className="text-sm text-muted-foreground tabular-nums">
                    {`${originLabel(item.origin)}, ${relativeTime(item.created_at)}`}
                </span>
                {linked && (
                    <Link
                        href={feedbackHref(item.id)}
                        className="ml-auto text-primary hover:underline"
                    >
                        Open review
                    </Link>
                )}
            </div>
            {extra.length > 0 && (
                <p className="whitespace-pre-wrap break-words">{extra.join("\n")}</p>
            )}
        </li>
    );
}

function FeedbackList({ items }: { items: RequestFeedback[] }) {
    const can = useCan();
    return (
        <Block label={items.length > 0 ? `Feedback (${items.length})` : "Feedback"}>
            {items.length === 0 ? (
                <Note>
                    None yet. Apps send it with <span className="font-mono">POST /v1/feedback</span>{" "}
                    and this request's response ID.
                </Note>
            ) : (
                <ul className="flex flex-col divide-y rounded-md border">
                    {items.map((item) => (
                        <FeedbackItem key={item.id} item={item} linked={can.build} />
                    ))}
                </ul>
            )}
        </Block>
    );
}

function statusText(row: RequestRow): string {
    const label = STATUS_CLASSES.find((item) => item.value === row.status_class)?.label ?? "";
    return `${row.status} ${label}`;
}

function facts(row: RequestRow): [string, ReactNode][] {
    const requested: [string, ReactNode][] =
        row.model === row.model_key ? [] : [["Requested as", row.model]];
    return [
        [
            "Time",
            <span key="at" className="tabular-nums">
                {`${exactTime(row.at)} (${relativeTime(row.at)})`}
            </span>,
        ],
        ["Model", <ModelName key="model" name={row.model_name} deleted={row.deleted} />],
        [
            "API name",
            <span key="api" className="flex min-w-0 items-center gap-1">
                <span className="min-w-0 font-mono break-all">{apiName(row)}</span>
                <CopyButton value={apiName(row)} label="Copy API name" />
            </span>,
        ],
        [
            "Version",
            <span key="version" className="tabular-nums">
                {row.version === null ? "–" : `v${row.version}`}
            </span>,
        ],
        ...requested,
        [
            "Endpoint",
            <span key="kind" className="font-mono">
                {REQUEST_KINDS[row.kind].path}
            </span>,
        ],
        ["API key", row.key_name ?? "Deleted key"],
        [
            "Status",
            <StatusText key="status" tone={STATUS_TONES[row.status_class]}>
                <span className="tabular-nums">{statusText(row)}</span>
            </StatusText>,
        ],
        [
            "Latency",
            <span key="latency" className="tabular-nums">
                {milliseconds(row.latency_ms)}
            </span>,
        ],
        [
            "Tokens in / out",
            <span key="tokens" className="tabular-nums">
                {`${count(row.prompt_tokens)} / ${count(row.completion_tokens)}`}
            </span>,
        ],
        ["Finish reason", row.finish_reason ?? "–"],
        ...(row.blocked_by
            ? [
                  [
                      "Blocked by",
                      <span key="blocked">
                          <span className="font-mono">{row.blocked_by}</span>
                          {row.blocked_for?.length ? ` · ${row.blocked_for.join(", ")}` : ""}
                      </span>,
                  ] as [string, ReactNode],
              ]
            : []),
        [
            "Response ID",
            row.response_id ? (
                <span key="response" className="flex min-w-0 items-center gap-1">
                    <span className="min-w-0 font-mono break-all">{row.response_id}</span>
                    <CopyButton value={row.response_id} label="Copy response ID" />
                </span>
            ) : (
                <span key="response" className="text-muted-foreground">
                    None, the request did not get an answer
                </span>
            ),
        ],
        ...(row.trace_id
            ? [
                  [
                      "Trace ID",
                      <span key="trace" className="flex min-w-0 items-center gap-1">
                          <span className="min-w-0 font-mono break-all">{row.trace_id}</span>
                          <CopyButton value={row.trace_id} label="Copy trace ID" />
                      </span>,
                  ] as [string, ReactNode],
              ]
            : []),
    ];
}

export function RequestDialog({
    id,
    loaded,
    onClose,
}: {
    id: number | null;
    loaded: RequestRow | undefined;
    onClose: () => void;
}) {
    const detail = useRequestDetail(id);
    const row = detail.data ?? loaded;
    return (
        <Dialog open={id !== null} onOpenChange={(open) => !open && onClose()}>
            <DialogContent className="sm:max-w-2xl">
                <DialogHeader>
                    <DialogTitle>{row ? modelLabel(row) : `Request ${id}`}</DialogTitle>
                    {row ? (
                        <DialogDescription>
                            {`Request ${row.id}, ${exactTime(row.at)}, key ${row.key_name ?? "deleted"}`}
                        </DialogDescription>
                    ) : (
                        !detail.error && <SkeletonBar className="w-96" />
                    )}
                </DialogHeader>
                {row ? (
                    <ErrorLine error={detail.error} onRetry={detail.refetch} />
                ) : (
                    <SectionError error={detail.error} retry={detail.refetch} />
                )}
                {!row && !detail.error && <SkeletonFacts label="Loading the request" rows={8} />}
                {row && (
                    <div className="flex min-w-0 flex-col gap-6">
                        <Facts items={facts(row)} />
                        {detail.data && <Bodies detail={detail.data} />}
                        {detail.data && <FeedbackList items={detail.data.feedback} />}
                    </div>
                )}
            </DialogContent>
        </Dialog>
    );
}
