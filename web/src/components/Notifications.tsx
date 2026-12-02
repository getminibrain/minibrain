import {
    IconAlertTriangle,
    IconArrowRight,
    IconBell,
    IconCheck,
    IconChecks,
    IconCircleCheck,
    IconCircleX,
    IconInbox,
    IconInfoCircle,
    IconSettings,
    type TablerIcon,
} from "@tabler/icons-react";
import {
    Button,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    SegmentedTabs,
    Skeleton,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { useRailCollapsed } from "obp-ui/shell";
import { useState } from "react";
import { usePerson } from "~/api/authQueries";
import {
    type InboxShow,
    type NotificationInfo,
    type NotificationTone,
    useInbox,
    useMarkRead,
} from "~/api/notificationQueries";
import { ErrorLine } from "~/components/Section";
import { ACCOUNT_PATH } from "~/components/navigation";
import { exactTime, relativeTime } from "~/lib/time";
import { YOUR_ACCOUNT } from "~/pages/settings/settingsIndex";

const DAY_MS = 24 * 60 * 60 * 1000;
const SKELETON_ROWS = ["first", "second", "third"];

const TONE_ICONS: Record<NotificationTone, TablerIcon> = {
    success: IconCircleCheck,
    info: IconInfoCircle,
    warning: IconAlertTriangle,
    destructive: IconCircleX,
};

const TONE_BOX: Record<NotificationTone, string> = {
    success: "border-success/30 text-success",
    info: "border-info/30 text-info",
    warning: "border-warning/40 text-warning",
    destructive: "border-destructive/40 text-destructive",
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

function groupsOf(items: NotificationInfo[], show: InboxShow, now: number): Group[] {
    const action = items.filter((item) => item.needs_action);
    const rest = show === "action" ? [] : items.filter((item) => !item.needs_action);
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

function ToneBox({ tone }: { tone: NotificationTone }) {
    const Icon = TONE_ICONS[tone];
    return (
        <span
            className={cn(
                "flex size-8 shrink-0 items-center justify-center rounded-md border bg-card",
                TONE_BOX[tone],
            )}
        >
            <Icon role="img" aria-label={TONE_WORDS[tone]} className="size-4" />
        </span>
    );
}

function MarkReadButton({ onRead }: { onRead: () => void }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label="Mark read"
                    onClick={onRead}
                    className="text-muted-foreground opacity-0 transition-opacity duration-150 group-hover/note:opacity-100 focus-visible:opacity-100 motion-reduce:transition-none"
                >
                    <IconCheck />
                </Button>
            </TooltipTrigger>
            <TooltipContent>Mark read</TooltipContent>
        </Tooltip>
    );
}

function NotificationRow({
    item,
    onOpen,
    onRead,
}: {
    item: NotificationInfo;
    onOpen: (item: NotificationInfo) => void;
    onRead: (item: NotificationInfo) => void;
}) {
    return (
        <li
            className={cn(
                "group/note relative flex gap-3 rounded-md px-3 py-2.5 hover:bg-secondary",
                !item.read && "bg-accent/15",
            )}
        >
            <ToneBox tone={item.tone} />
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <Link
                    href={item.href}
                    onClick={() => onOpen(item)}
                    className={cn(
                        "break-words text-foreground outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-ring",
                        !item.read && "font-medium",
                    )}
                >
                    {item.text}
                </Link>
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
            <span className="relative z-10 flex w-7 shrink-0 flex-col items-center gap-1">
                {!item.read && (
                    <>
                        <span
                            role="img"
                            aria-label="Unread"
                            className="mt-1.5 size-2 rounded-full bg-primary group-hover/note:hidden"
                        />
                        <span className="hidden group-hover/note:block group-focus-within/note:block">
                            <MarkReadButton onRead={() => onRead(item)} />
                        </span>
                    </>
                )}
            </span>
        </li>
    );
}

function LoadingRows() {
    return (
        <ul aria-hidden="true" className="flex flex-col gap-1 p-2">
            {SKELETON_ROWS.map((row) => (
                <li key={row} className="flex gap-3 px-3 py-2.5">
                    <Skeleton className="size-8 rounded-md" />
                    <span className="flex flex-1 flex-col gap-2">
                        <Skeleton className="h-4 w-4/5" />
                        <Skeleton className="h-3 w-2/5" />
                    </span>
                </li>
            ))}
        </ul>
    );
}

function Empty({ show }: { show: InboxShow }) {
    return (
        <div className="flex flex-col items-center gap-2 px-6 py-10 text-center">
            <span className="flex size-10 items-center justify-center rounded-lg border bg-card text-success">
                <IconCircleCheck className="size-5" />
            </span>
            <p className="font-medium">
                {show === "action" ? "Nothing needs you." : "You're all caught up."}
            </p>
            <p className="max-w-64 text-sm text-muted-foreground">
                Finished trainings, deploys and anything that needs your attention show up here.
            </p>
        </div>
    );
}

function InboxBody({
    show,
    onClose,
}: {
    show: InboxShow;
    onClose: () => void;
}) {
    const inbox = useInbox(show);
    const markRead = useMarkRead();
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
    const groups = groupsOf(inbox.data.items, show, Date.now());
    if (groups.length === 0) {
        return <Empty show={show} />;
    }
    const read = (item: NotificationInfo) => {
        if (!item.read) {
            markRead.mutate([item.id]);
        }
    };
    return (
        <div className="max-h-[min(32rem,65vh)] overflow-y-auto overscroll-contain p-2">
            {groups.map((group) => (
                <section key={group.key} aria-label={group.title} className="flex flex-col">
                    <h3 className="flex items-center gap-2 px-3 pt-2 pb-1 text-sm font-medium text-muted-foreground">
                        {group.title}
                        <span className="tabular-nums text-faint">{group.items.length}</span>
                    </h3>
                    <ul className="flex flex-col gap-0.5">
                        {group.items.map((item) => (
                            <NotificationRow
                                key={item.id}
                                item={item}
                                onRead={read}
                                onOpen={(opened) => {
                                    read(opened);
                                    onClose();
                                }}
                            />
                        ))}
                    </ul>
                </section>
            ))}
        </div>
    );
}

function InboxPanel({ onClose }: { onClose: () => void }) {
    const [show, setShow] = useState<InboxShow>("all");
    const all = useInbox("all");
    const markRead = useMarkRead();
    const unread = all.data?.unread ?? 0;
    const action = all.data?.needs_action ?? 0;
    return (
        <div className="flex flex-col">
            <div className="flex items-center gap-3 border-b px-4 py-3">
                <span className="flex size-8 items-center justify-center rounded-md border bg-card text-muted-foreground">
                    <IconInbox className="size-4" />
                </span>
                <div className="flex min-w-0 flex-1 flex-col">
                    <h2 className="font-semibold">Notifications</h2>
                    <span className="text-sm text-muted-foreground tabular-nums">
                        {unread > 0 ? `${unread} unread` : "All read"}
                    </span>
                </div>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="Mark all read"
                            disabled={unread === 0}
                            loading={markRead.isPending}
                            onClick={() => markRead.mutate(null)}
                        >
                            <IconChecks />
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>Mark all read</TooltipContent>
                </Tooltip>
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button variant="ghost" size="icon-sm" asChild>
                            <Link
                                href={`${ACCOUNT_PATH}#${YOUR_ACCOUNT.notifications.anchor}`}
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
            <div className="border-b px-4 py-2">
                <SegmentedTabs
                    size="sm"
                    active={show}
                    onSelect={(next) => setShow(next as InboxShow)}
                    tabs={[
                        { key: "all", label: "All" },
                        {
                            key: "action",
                            label: "Needs action",
                            badge: action > 0 ? action : undefined,
                        },
                    ]}
                />
            </div>
            <InboxBody show={show} onClose={onClose} />
        </div>
    );
}

function bellLabel(unread: number): string {
    return unread === 0 ? "Notifications" : `Notifications, ${unread} unread`;
}

export function NotificationBell({ side = "bottom" }: { side?: "bottom" | "right" }) {
    const person = usePerson();
    const [open, setOpen] = useState(false);
    const inbox = useInbox("all");
    if (!person?.role) {
        return null;
    }
    const unread = inbox.data?.unread ?? 0;
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <Tooltip>
                <TooltipTrigger asChild>
                    <PopoverTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label={bellLabel(unread)}
                            className="relative text-muted-foreground hover:text-foreground data-popup-open:bg-secondary data-popup-open:text-foreground"
                        >
                            <IconBell />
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
                <InboxPanel onClose={() => setOpen(false)} />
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
