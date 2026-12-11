import {
    IconAlertTriangle,
    IconArrowRight,
    IconBell,
    IconCircleCheck,
    IconCircleX,
    IconClearAll,
    IconInfoCircle,
    IconSettings,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import {
    Button,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { useRailCollapsed } from "obp-ui/shell";
import { useState } from "react";
import { usePerson } from "~/api/authQueries";
import {
    type NotificationInfo,
    type NotificationTone,
    useClearNotifications,
    useInbox,
    useMarkRead,
} from "~/api/notificationQueries";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { count } from "~/lib/format";
import { NOTIFICATIONS_ANCHOR, SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { exactTime, relativeTime } from "~/lib/time";

const DAY_MS = 24 * 60 * 60 * 1000;
const SKELETON_ROWS = ["first", "second", "third"];

const TONE_ICONS: Record<NotificationTone, TablerIcon> = {
    success: IconCircleCheck,
    info: IconInfoCircle,
    warning: IconAlertTriangle,
    destructive: IconCircleX,
};

const TONE_TEXT: Record<NotificationTone, string> = {
    success: "text-success",
    info: "text-info",
    warning: "text-warning",
    destructive: "text-destructive",
};

const TONE_WORDS: Record<NotificationTone, string> = {
    success: "Done",
    info: "Note",
    warning: "Warning",
    destructive: "Failed",
};

const CATEGORY_LABELS: Record<NotificationInfo["category"], string> = {
    health: "Platform",
    models: "Models",
    review: "Review",
    keys: "API keys",
    training: "Training",
    evaluation: "Evaluation",
    deploys: "Deploys",
    downloads: "Downloads",
    updates: "Updates",
};

type Group = { key: string; title: string; items: NotificationInfo[] };

function dayStart(moment: number): number {
    const day = new Date(moment);
    day.setHours(0, 0, 0, 0);
    return day.getTime();
}

function ageGroup(raised: string, now: number): string {
    const today = dayStart(now);
    const at = Date.parse(raised);
    if (at >= today) {
        return "Today";
    }
    if (at >= today - DAY_MS) {
        return "Yesterday";
    }
    return at >= today - 6 * DAY_MS ? "This week" : "Earlier";
}

function groupsOf(items: NotificationInfo[], now: number): Group[] {
    const action = items.filter((item) => item.needs_action);
    const rest = items.filter((item) => !item.needs_action);
    const groups: Group[] =
        action.length > 0 ? [{ key: "action", title: "Needs action", items: action }] : [];
    for (const item of rest) {
        const title = ageGroup(item.raised_at, now);
        const last = groups.at(-1);
        if (last && last.key === title) {
            last.items.push(item);
        } else {
            groups.push({ key: title, title, items: [item] });
        }
    }
    return groups;
}

function ToneIcon({ tone }: { tone: NotificationTone }) {
    const Icon = TONE_ICONS[tone];
    return (
        <Icon
            role="img"
            aria-label={TONE_WORDS[tone]}
            className={cn("size-6 shrink-0 self-center", TONE_TEXT[tone])}
        />
    );
}

function ClearButton({ onClear }: { onClear: () => void }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Clear"
                    onClick={onClear}
                    className="text-muted-foreground opacity-0 transition-opacity duration-150 group-hover/note:opacity-100 focus-visible:opacity-100 motion-reduce:transition-none"
                >
                    <IconX />
                </Button>
            </TooltipTrigger>
            <TooltipContent>Clear</TooltipContent>
        </Tooltip>
    );
}

function RowMark({
    item,
    fresh,
    onClear,
}: {
    item: NotificationInfo;
    fresh: boolean;
    onClear: (item: NotificationInfo) => void;
}) {
    if (!fresh && item.needs_action) {
        return null;
    }
    return (
        <span className="relative z-10 -my-1 -mr-1.5 flex h-7 w-7 shrink-0 items-center justify-center">
            {fresh && (
                <span
                    role="img"
                    aria-label="New"
                    className={cn(
                        "size-2 rounded-full bg-primary",
                        !item.needs_action &&
                            "group-focus-within/note:hidden group-hover/note:hidden",
                    )}
                />
            )}
            {!item.needs_action && (
                <span
                    className={cn(
                        fresh && "hidden group-hover/note:block group-focus-within/note:block",
                    )}
                >
                    <ClearButton onClear={() => onClear(item)} />
                </span>
            )}
        </span>
    );
}

function NotificationRow({
    item,
    fresh,
    onOpen,
    onClear,
}: {
    item: NotificationInfo;
    fresh: boolean;
    onOpen: () => void;
    onClear: (item: NotificationInfo) => void;
}) {
    return (
        <li
            className={cn(
                "group/note relative flex gap-3 rounded-md px-3 py-2.5 hover:bg-secondary",
                fresh && "bg-accent/15",
            )}
        >
            <ToneIcon tone={item.tone} />
            <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex min-w-0 items-start gap-2">
                    <Link
                        href={item.href}
                        onClick={onOpen}
                        className={cn(
                            "min-w-0 flex-1 break-words text-foreground outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-ring",
                            fresh && "font-medium",
                        )}
                    >
                        {item.text}
                    </Link>
                    <RowMark item={item} fresh={fresh} onClear={onClear} />
                </div>
                <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
                    <span>{CATEGORY_LABELS[item.category]}</span>
                    <span aria-hidden="true">·</span>
                    <time
                        dateTime={item.raised_at}
                        title={exactTime(item.raised_at)}
                        className="tabular-nums"
                    >
                        {relativeTime(item.raised_at)}
                    </time>
                    <span className="ml-auto flex items-center gap-1 font-medium text-primary">
                        {item.action}
                        <IconArrowRight aria-hidden="true" className="size-3.5" />
                    </span>
                </span>
            </div>
        </li>
    );
}

function LoadingRows() {
    return (
        <SkeletonRows
            label="Loading notifications"
            rows={SKELETON_ROWS.length}
            lines={2}
            columns={["avatar", "fill"]}
            className="gap-1 divide-y-0 p-2"
            rowClassName="items-start px-3 py-2.5"
        />
    );
}

function Empty() {
    return (
        <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
            <span className="flex size-10 items-center justify-center rounded-lg border bg-card text-success">
                <IconCircleCheck className="size-5" />
            </span>
            <p className="font-medium">You're all caught up.</p>
            <p className="max-w-64 text-sm text-muted-foreground">
                Finished trainings, deploys and anything that needs your attention show up here.
            </p>
        </div>
    );
}

function GroupTitle({ group }: { group: Group }) {
    return (
        <h3 className="flex items-center gap-2 px-3 pt-2 pb-1 text-sm font-medium text-muted-foreground">
            {group.title}
            <span className="tabular-nums text-faint">{group.items.length}</span>
            {group.key === "action" && (
                <span className="ml-auto font-normal text-faint">Leaves when fixed</span>
            )}
        </h3>
    );
}

function InboxBody({ fresh, onClose }: { fresh: Set<number>; onClose: () => void }) {
    const inbox = useInbox("all");
    const clear = useClearNotifications();
    if (inbox.error) {
        return (
            <div className="px-4 py-3">
                <ErrorLine error={inbox.error} onRetry={inbox.refetch} />
            </div>
        );
    }
    if (inbox.isPending) {
        return <LoadingRows />;
    }
    const groups = groupsOf(inbox.data.items, Date.now());
    if (groups.length === 0) {
        return <Empty />;
    }
    const hidden = inbox.data.total - inbox.data.items.length;
    return (
        <div className="max-h-[min(32rem,65vh)] overflow-y-auto overscroll-contain p-2">
            {groups.map((group) => (
                <section key={group.key} aria-label={group.title} className="flex flex-col">
                    <GroupTitle group={group} />
                    <ul className="flex flex-col gap-0.5">
                        {group.items.map((item) => (
                            <NotificationRow
                                key={item.id}
                                item={item}
                                fresh={fresh.has(item.id)}
                                onOpen={onClose}
                                onClear={(cleared) => clear.mutate([cleared.id])}
                            />
                        ))}
                    </ul>
                </section>
            ))}
            {hidden > 0 && (
                <p className="px-2 pt-2 pb-1 text-sm text-muted-foreground tabular-nums">
                    {`Showing the newest ${count(inbox.data.items.length)} of ${count(inbox.data.total)}. Clear all to see older ones.`}
                </p>
            )}
        </div>
    );
}

function InboxPanel({ fresh, onClose }: { fresh: Set<number>; onClose: () => void }) {
    const all = useInbox("all");
    const clear = useClearNotifications();
    const items = all.data?.items ?? [];
    const finished = items.filter((item) => !item.needs_action).length;
    return (
        <div className="flex flex-col">
            <div className="flex items-center gap-2 border-b py-2 pr-2 pl-4">
                <h2 className="flex min-w-0 flex-1 items-baseline gap-2 font-semibold">
                    Notifications
                    {fresh.size > 0 && (
                        <span className="text-sm font-normal text-muted-foreground tabular-nums">
                            {`${fresh.size} new`}
                        </span>
                    )}
                </h2>
                <Button
                    variant="ghost"
                    size="sm"
                    disabled={finished === 0}
                    loading={clear.isPending}
                    onClick={() => clear.mutate(null)}
                    title="Clear what has finished. What needs action leaves when it is fixed."
                >
                    <IconClearAll />
                    Clear all
                </Button>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button variant="ghost" size="icon-sm" asChild>
                            <Link
                                href={settingsHref(
                                    SETTINGS_PATHS.preferences,
                                    NOTIFICATIONS_ANCHOR,
                                )}
                                aria-label="Notification settings"
                                onClick={onClose}
                            >
                                <IconSettings />
                            </Link>
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>Choose what you're told about</TooltipContent>
                </Tooltip>
            </div>
            <InboxBody fresh={fresh} onClose={onClose} />
        </div>
    );
}

function bellLabel(unread: number): string {
    return unread === 0 ? "Notifications" : `Notifications, ${unread} unread`;
}

export function NotificationBell({ side = "bottom" }: { side?: "bottom" | "right" }) {
    const person = usePerson();
    const [open, setOpen] = useState(false);
    const [fresh, setFresh] = useState<Set<number>>(new Set());
    const inbox = useInbox("all");
    const markRead = useMarkRead();
    if (!person?.role) {
        return null;
    }
    const unread = inbox.data?.unread ?? 0;
    const change = (next: boolean) => {
        if (next) {
            setFresh(
                new Set(
                    (inbox.data?.items ?? []).filter((item) => !item.read).map((item) => item.id),
                ),
            );
            if (unread > 0) {
                markRead.mutate(null);
            }
        }
        setOpen(next);
    };
    return (
        <Popover open={open} onOpenChange={change}>
            <Tooltip>
                <TooltipTrigger asChild>
                    <PopoverTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label={bellLabel(unread)}
                            className="relative text-muted-foreground hover:text-foreground data-popup-open:bg-secondary data-popup-open:text-foreground"
                        >
                            <IconBell className="size-4.5" />
                            {unread > 0 && (
                                <span
                                    aria-hidden="true"
                                    className="absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-background"
                                />
                            )}
                        </Button>
                    </PopoverTrigger>
                </TooltipTrigger>
                <TooltipContent side={side === "right" ? "right" : "bottom"}>
                    {unread > 0 ? `${unread} unread` : "Notifications"}
                </TooltipContent>
            </Tooltip>
            <PopoverContent
                side={side}
                align="start"
                sideOffset={8}
                className="w-[26rem] p-0"
                initialFocus={false}
            >
                <InboxPanel fresh={fresh} onClose={() => setOpen(false)} />
            </PopoverContent>
        </Popover>
    );
}

export function CollapsedNotificationBell() {
    const collapsed = useRailCollapsed();
    if (!collapsed) {
        return null;
    }
    return (
        <div className="mb-1 flex justify-center">
            <NotificationBell side="right" />
        </div>
    );
}
