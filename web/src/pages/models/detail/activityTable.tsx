import { IconChevronRight, IconHistory } from "@tabler/icons-react";
import {
    Button,
    Link,
    StatusDot,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { Fragment, type ReactNode, useState } from "react";
import type { ModelRow } from "~/api/client";
import { type ModelActivityEvent, useModelActivity } from "~/api/modelPageQueries";
import { SectionError } from "~/components/ErrorState";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine, PanelSection, PanelSections } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { count, percent } from "~/lib/format";
import { auditHref, jobHref, modelVersionHref } from "~/lib/modelLinks";
import { exactTime } from "~/lib/time";
import {
    Deleted,
    type Entry,
    MARKER,
    MARKER_STATE,
    best,
    dayLabel,
    entries,
    hrefOf,
    runText,
    toneOf,
} from "./activity";

const PAGE = 50;
const LIMIT = 200;
const CLOCK = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const COLUMNS = 5;

function sentenceCase(text: string): string {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

function Time({ at }: { at: string }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <time dateTime={at} className="text-muted-foreground tabular-nums">
                    {CLOCK.format(new Date(at))}
                </time>
            </TooltipTrigger>
            <TooltipContent>{exactTime(at)}</TooltipContent>
        </Tooltip>
    );
}

function Who({ event }: { event: ModelActivityEvent }) {
    if (!event.actor_name) {
        return <span className="text-muted-foreground">minibrain</span>;
    }
    if (event.actor_name === event.actor) {
        return <span className="block truncate">{event.actor_name}</span>;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="block truncate">{event.actor_name}</span>
            </TooltipTrigger>
            <TooltipContent>{event.actor}</TooltipContent>
        </Tooltip>
    );
}

function What({ row, event }: { row: ModelRow; event: ModelActivityEvent }) {
    const text = sentenceCase(event.what);
    const link = event.link;
    const href = hrefOf(row, event);
    const label = link?.kind !== "version" ? (link?.label ?? "") : "";
    const at = label && (href || link?.deleted) ? text.lastIndexOf(label) : -1;
    if (at < 0) {
        return <span className="break-words">{text}</span>;
    }
    return (
        <span className="break-words">
            {text.slice(0, at)}
            {href ? (
                <Link href={href} className="text-primary hover:underline">
                    {label}
                </Link>
            ) : (
                <Deleted label={label} />
            )}
            {text.slice(at + label.length)}
        </span>
    );
}

function Version({ row, event }: { row: ModelRow; event: ModelActivityEvent }) {
    const number = event.version;
    if (number === null || number === undefined) {
        return <span className="text-muted-foreground">–</span>;
    }
    if (event.link?.kind === "version" && event.link.deleted) {
        return <Deleted label={`v${number}`} />;
    }
    return (
        <Link
            href={modelVersionHref(row.key, number)}
            className="text-primary tabular-nums hover:underline"
        >
            {`v${number}`}
        </Link>
    );
}

type Part = { key: string; node: ReactNode };

function detailParts(event: ModelActivityEvent): Part[] {
    const parts: Part[] = [];
    if (event.score !== null && event.score !== undefined) {
        parts.push({
            key: "score",
            node: <span className="tabular-nums">{percent(event.score)}</span>,
        });
    }
    if (event.pool) {
        parts.push({
            key: "pool",
            node: (
                <span className="flex min-w-0 items-baseline gap-1">
                    <span className="shrink-0 text-muted-foreground">on</span>
                    <PoolLink name={event.pool} />
                </span>
            ),
        });
    }
    if (event.detail) {
        parts.push({
            key: "detail",
            node: (
                <span
                    className={cn(
                        "min-w-0 break-words",
                        event.tone === "failed" ? "text-destructive" : "text-muted-foreground",
                    )}
                >
                    {event.detail}
                </span>
            ),
        });
    }
    if (event.job) {
        parts.push({
            key: "job",
            node: (
                <Link
                    href={jobHref(event.job)}
                    className="shrink-0 text-primary tabular-nums hover:underline"
                >
                    {`Job #${event.job.id}`}
                </Link>
            ),
        });
    }
    return parts;
}

function Details({ event }: { event: ModelActivityEvent }) {
    const parts = detailParts(event);
    if (parts.length === 0) {
        return <span className="text-muted-foreground">–</span>;
    }
    return (
        <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
            {parts.map((part, index) => (
                <Fragment key={part.key}>
                    {index > 0 && <span className="text-faint">·</span>}
                    {part.node}
                </Fragment>
            ))}
        </span>
    );
}

function EventRow({
    row,
    event,
    nested = false,
}: { row: ModelRow; event: ModelActivityEvent; nested?: boolean }) {
    return (
        <TableRow className={cn("hover:bg-transparent", nested && "text-muted-foreground")}>
            <TableCell className="pl-panel align-top">
                <Time at={event.at} />
            </TableCell>
            <TableCell className="max-w-48 align-top">
                {nested ? null : <Who event={event} />}
            </TableCell>
            <TableCell className="align-top">
                <span className={cn("flex min-w-0 items-baseline gap-2", nested && "pl-6")}>
                    <StatusDot
                        tone={MARKER[event.tone]}
                        state={MARKER_STATE[event.tone]}
                        since={event.at}
                        className="shrink-0 self-center"
                    />
                    {event.tone === "failed" && <span className="sr-only">Failed: </span>}
                    <What row={row} event={event} />
                </span>
            </TableCell>
            <TableCell className="align-top">
                <Version row={row} event={event} />
            </TableCell>
            <TableCell className="pr-panel align-top">
                <Details event={event} />
            </TableCell>
        </TableRow>
    );
}

function RunRow({ row, entry }: { row: ModelRow; entry: Entry }) {
    const [open, setOpen] = useState(false);
    const head = entry.head;
    const top = best(entry.run);
    return (
        <>
            <TableRow className="hover:bg-transparent">
                <TableCell className="pl-panel align-top">
                    <Time at={head.at} />
                </TableCell>
                <TableCell className="max-w-48 align-top">
                    <Who event={head} />
                </TableCell>
                <TableCell className="align-top">
                    <button
                        type="button"
                        aria-expanded={open}
                        onClick={() => setOpen(!open)}
                        className="flex min-w-0 items-baseline gap-2 rounded-sm text-left hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                    >
                        <StatusDot
                            tone={MARKER[toneOf(entry.run)]}
                            state={MARKER_STATE[toneOf(entry.run)]}
                            className="shrink-0 self-center"
                        />
                        <span>{sentenceCase(runText(head, entry.run.length))}</span>
                        <IconChevronRight
                            aria-hidden="true"
                            className={cn(
                                "size-4 shrink-0 self-center text-muted-foreground",
                                open && "rotate-90",
                            )}
                        />
                    </button>
                </TableCell>
                <TableCell className="align-top">
                    {top?.version !== null && top?.version !== undefined ? (
                        <Version row={row} event={top} />
                    ) : (
                        <span className="text-muted-foreground">–</span>
                    )}
                </TableCell>
                <TableCell className="pr-panel align-top">
                    {top ? (
                        <span className="text-muted-foreground tabular-nums">{`best ${percent(top.score)}`}</span>
                    ) : (
                        <span className="text-muted-foreground tabular-nums">{`${count(entry.run.length)} events`}</span>
                    )}
                </TableCell>
            </TableRow>
            {open &&
                entry.run.map((event) => (
                    <EventRow key={event.id} row={row} event={event} nested />
                ))}
        </>
    );
}

type Line = { kind: "day"; key: string; label: string } | { kind: "entry"; entry: Entry };

function lines(shown: Entry[]): Line[] {
    const found: Line[] = [];
    let last = "";
    for (const entry of shown) {
        const label = dayLabel(entry.head.at);
        if (label !== last) {
            found.push({ kind: "day", key: `day-${entry.key}`, label });
            last = label;
        }
        found.push({ kind: "entry", entry });
    }
    return found;
}

function ActivityRows({ row, shown }: { row: ModelRow; shown: Entry[] }) {
    return (
        <Table aria-label={`Activity of ${row.name}`} className="table-fixed">
            <TableHeader>
                <TableRow className="hover:bg-transparent">
                    <TableHead className="w-24 pl-panel">When</TableHead>
                    <TableHead className="w-48">Who</TableHead>
                    <TableHead>What</TableHead>
                    <TableHead className="w-24">Version</TableHead>
                    <TableHead className="w-[32%] pr-panel">Details</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {lines(shown).map((line) =>
                    line.kind === "day" ? (
                        <TableRow key={line.key} className="bg-muted hover:bg-muted">
                            <TableCell
                                colSpan={COLUMNS}
                                className="h-8 py-1 pl-panel text-sm font-medium text-muted-foreground"
                            >
                                {line.label}
                            </TableCell>
                        </TableRow>
                    ) : line.entry.run.length > 1 ? (
                        <RunRow key={line.entry.key} row={row} entry={line.entry} />
                    ) : (
                        <EventRow key={line.entry.key} row={row} event={line.entry.head} />
                    ),
                )}
            </TableBody>
        </Table>
    );
}

function Footer({
    shown,
    more,
    total,
    loaded,
    admin,
    onMore,
}: {
    shown: number;
    more: boolean;
    total: number;
    loaded: number;
    admin: boolean;
    onMore: () => void;
}) {
    const capped = !more && total > loaded;
    return (
        <div className="flex min-h-12 items-center justify-between gap-3 border-t px-panel py-2">
            <span className="text-sm text-muted-foreground tabular-nums">
                {capped
                    ? `Showing the latest ${count(loaded)} of ${count(total)} events.${admin ? "" : " An admin can see the rest in the audit log."}`
                    : `${count(shown)} of ${count(Math.max(total, shown))} events`}
            </span>
            {more && (
                <Button variant="outline" size="sm" onClick={onMore}>
                    Show more
                </Button>
            )}
        </div>
    );
}

export function ActivityTab({ row }: { row: ModelRow }) {
    const can = useCan();
    const activity = useModelActivity(row.key, LIMIT);
    const [limit, setLimit] = useState(PAGE);
    const events = activity.data?.events ?? [];
    const all = entries(events);
    const shown = all.slice(0, limit);
    const more = all.length > shown.length;
    const total = activity.data?.total ?? 0;
    const shownEvents = shown.reduce((sum, entry) => sum + entry.run.length, 0);
    return (
        <PanelSections>
            <PanelSection
                icon={IconHistory}
                title="Activity"
                description="Who changed what, newest first."
                actions={
                    can.admin && (
                        <Button variant="outline" asChild>
                            <Link href={auditHref(row.key)}>
                                <IconHistory />
                                Audit log
                            </Link>
                        </Button>
                    )
                }
                flush
            >
                {activity.error && shown.length > 0 && (
                    <div className="border-b px-panel py-2">
                        <ErrorLine error={activity.error} onRetry={activity.refetch} />
                    </div>
                )}
                {activity.isLoading ? (
                    <SkeletonRows
                        label="Loading activity"
                        rows={8}
                        columns={["w-16", "w-32", "fill", "w-12", "w-40"]}
                        rowClassName="h-10 px-panel"
                    />
                ) : shown.length === 0 && activity.error ? (
                    <div className="p-panel">
                        <SectionError error={activity.error} retry={activity.refetch} />
                    </div>
                ) : shown.length === 0 ? (
                    <p className="p-panel text-muted-foreground">
                        Nothing yet. Training, deploys and keys show here.
                    </p>
                ) : (
                    <>
                        <ActivityRows row={row} shown={shown} />
                        <Footer
                            shown={shownEvents}
                            more={more}
                            total={total}
                            loaded={events.length}
                            admin={can.admin}
                            onMore={() => setLimit(limit + PAGE)}
                        />
                    </>
                )}
            </PanelSection>
        </PanelSections>
    );
}
