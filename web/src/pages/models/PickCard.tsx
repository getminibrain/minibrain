import { IconArrowsExchange } from "@tabler/icons-react";
import { Button } from "obp-ui";
import type { ReactNode } from "react";

export function PickTile({ children }: { children: ReactNode }) {
    return (
        <span
            aria-hidden="true"
            className="flex size-8 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground [&_svg]:size-5"
        >
            {children}
        </span>
    );
}

export function PickHeader({
    logo,
    title,
    badge,
    facts,
    action,
}: {
    logo: ReactNode;
    title: ReactNode;
    badge?: ReactNode;
    facts?: ReactNode;
    action: ReactNode;
}) {
    return (
        <div className="flex items-center gap-3 px-3 py-2.5">
            {logo}
            <div className="flex min-w-0 flex-1 flex-col">
                <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className="truncate font-medium">{title}</span>
                    {badge}
                </span>
                {facts && (
                    <div className="text-sm text-pretty text-muted-foreground tabular-nums">
                        {facts}
                    </div>
                )}
            </div>
            {action}
        </div>
    );
}

export function PickFrame({ label, children }: { label?: string; children: ReactNode }) {
    return (
        <div
            role={label ? "group" : undefined}
            aria-label={label}
            className="@container flex w-full min-w-0 flex-col rounded-lg border"
        >
            {children}
        </div>
    );
}

export function PickFooter({ children }: { children: ReactNode }) {
    return <div className="flex flex-col gap-2.5 border-t px-3 py-3 empty:hidden">{children}</div>;
}

export function ChangeButton({
    id,
    label,
    onClick,
}: {
    id: string;
    label: string;
    onClick: () => void;
}) {
    return (
        <Button
            id={id}
            type="button"
            variant="outline"
            aria-label={label}
            aria-haspopup="dialog"
            onClick={onClick}
        >
            <IconArrowsExchange aria-hidden="true" />
            Change
        </Button>
    );
}
