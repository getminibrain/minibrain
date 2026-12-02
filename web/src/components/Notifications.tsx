import {
    IconAlertTriangle,
    IconBell,
    IconChecks,
    IconCircleCheck,
    IconCircleX,
    IconInfoCircle,
    type TablerIcon,
} from "@tabler/icons-react";
import {
    Button,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    SegmentedTabs,
    StatusDot,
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
import { relativeTime } from "~/lib/time";

const MOST_SHOWN = 99;
const EMPTY = "Nothing needs you.";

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

function shownCount(count: number): string {
    return count > MOST_SHOWN ? `${MOST_SHOWN}+` : String(count);
}

function bellLabel(unread: number): string {
    return unread === 0 ? "Notifications" : `Notifications, ${unread} unread`;
}

function NotificationRow({
    item,
    onOpen,
}: {
    item: NotificationInfo;
    onOpen: (item: NotificationInfo) => void;
}) {
    const Icon = TONE_ICONS[item.tone];
    return (
        <li className="flex gap-3 px-4 py-3">
            <Icon
                role="img"
                aria-label={TONE_WORDS[item.tone]}
                className={cn("mt-0.5 size-4 shrink-0", TONE_TEXT[item.tone])}
            />
            <div className="flex min-w-0 flex-1 flex-col gap-1">
                <p className={cn("break-words", !item.read && "font-medium")}>{item.text}</p>
                <div className="flex items-center gap-3 text-sm">
                    <time dateTime={item.raised_at} className="text-muted-foreground tabular-nums">
                        {relativeTime(item.raised_at)}
                    </time>
                    <Link
                        href={item.href}
                        onClick={() => onOpen(item)}
                        className="text-primary hover:underline"
                    >
                        {item.action}
                    </Link>
                </div>
            </div>
            {!item.read && <StatusDot tone="info" size="sm" label="Unread" className="mt-1.5" />}
        </li>
    );
}

function InboxPanel({ onClose }: { onClose: () => void }) {
    const [show, setShow] = useState<InboxShow>("all");
    const all = useInbox("all");
    const action = useInbox("action", show === "action");
    const shown = show === "action" ? action : all;
    const counts = shown.data ?? all.data;
    const markRead = useMarkRead();
    const items = shown.data?.items ?? [];
    const open = (item: NotificationInfo) => {
        if (!item.read) {
            markRead.mutate([item.id]);
        }
        onClose();
    };
    return (
        <div className="flex flex-col">
            <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
                <h2 className="text-base font-medium">Notifications</h2>
                <Button
                    variant="ghost"
                    size="sm"
                    disabled={!counts?.unread}
                    loading={markRead.isPending}
                    onClick={() => markRead.mutate(null)}
                >
                    <IconChecks />
                    Mark all read
                </Button>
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
                            badge: counts?.needs_action ? counts.needs_action : undefined,
                        },
                    ]}
                />
            </div>
            {shown.error ? (
                <div className="px-4 py-3">
                    <ErrorLine error={shown.error} onRetry={shown.refetch} />
                </div>
            ) : items.length > 0 ? (
                <ul className="max-h-96 divide-y overflow-y-auto">
                    {items.map((item) => (
                        <NotificationRow key={item.id} item={item} onOpen={open} />
                    ))}
                </ul>
            ) : (
                <p className="px-4 py-6 text-center text-muted-foreground">
                    {shown.isPending ? "Loading…" : EMPTY}
                </p>
            )}
        </div>
    );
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
            <PopoverTrigger asChild>
                <Button
                    variant="ghost"
                    size={unread > 0 ? "sm" : "icon-sm"}
                    aria-label={bellLabel(unread)}
                    title="Notifications"
                    className="text-muted-foreground hover:text-foreground"
                >
                    <IconBell />
                    {unread > 0 && (
                        <span className="text-sm text-primary tabular-nums">
                            {shownCount(unread)}
                        </span>
                    )}
                </Button>
            </PopoverTrigger>
            <PopoverContent side={side} align="start" className="w-96 p-0">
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
