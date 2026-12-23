import type { TablerIcon } from "@tabler/icons-react";
import {
    Busy,
    Card,
    CardAction,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
    InfoTip,
    InlineError,
    Skeleton,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import { RetryButton } from "~/components/RetryButton";
import { SkeletonBar } from "~/components/Skeletons";
import { errorDetails } from "~/lib/errorDetails";

export const FLUSH_GRID =
    "px-0 [--data-grid-surface:var(--card)] [&_[data-slot=data-grid]]:rounded-none [&_[data-slot=data-grid]]:border-0";

const CARD_GRID =
    "[--data-grid-surface:var(--card)] [&_[data-slot=data-grid]]:rounded-xl [&_[data-slot=data-grid]]:bg-card";

export function Section({
    title,
    caption,
    tip,
    actions,
    flush = false,
    children,
}: {
    title: string;
    caption?: ReactNode;
    tip?: ReactNode;
    actions?: ReactNode;
    flush?: boolean;
    children: ReactNode;
}) {
    return (
        <Card className={cn(flush && "gap-0 overflow-clip pb-0")}>
            <CardHeader className={cn(flush && "border-b")}>
                <CardTitle className={cn(tip && "flex items-center gap-2")}>
                    <h2>{title}</h2>
                    {tip && (
                        <InfoTip label={`About ${title.toLowerCase()}`} side="right">
                            {tip}
                        </InfoTip>
                    )}
                </CardTitle>
                {caption && <CardDescription>{caption}</CardDescription>}
                {actions && <CardAction className="flex items-center gap-2">{actions}</CardAction>}
            </CardHeader>
            <CardContent className={cn(flush && FLUSH_GRID)}>{children}</CardContent>
        </Card>
    );
}

const FLASH =
    "relative isolate before:pointer-events-none before:absolute before:-inset-x-2.5 before:-inset-y-1 before:-z-10 before:rounded-md before:bg-highlight before:opacity-0 before:transition-opacity before:duration-150 group-data-flash/panel:before:opacity-100 motion-reduce:before:transition-none";

export function PanelSection({
    icon: Icon,
    anchor,
    title,
    description,
    tip,
    actions,
    bare = false,
    flush = false,
    children,
}: {
    icon: TablerIcon;
    anchor?: string;
    title: string;
    description?: ReactNode;
    tip?: ReactNode;
    actions?: ReactNode;
    bare?: boolean;
    flush?: boolean;
    children: ReactNode;
}) {
    return (
        <section
            id={anchor}
            className={cn("group/panel flex scroll-my-24 flex-col gap-4", bare && CARD_GRID)}
        >
            <header className={cn("flex flex-wrap items-end justify-between gap-3", FLASH)}>
                <div className="flex min-w-0 flex-col gap-0.5">
                    <div className="flex items-center gap-2">
                        <h2 className="flex items-center gap-2 text-lg font-semibold">
                            <Icon
                                aria-hidden="true"
                                className="size-5 shrink-0 text-muted-foreground"
                            />
                            {title}
                        </h2>
                        {tip && (
                            <InfoTip label={`About ${title.toLowerCase()}`} side="right">
                                {tip}
                            </InfoTip>
                        )}
                    </div>
                    {description && (
                        <div className="pl-7 text-sm text-muted-foreground">{description}</div>
                    )}
                </div>
                {actions && <div className="flex items-center gap-2">{actions}</div>}
            </header>
            {bare ? (
                children
            ) : flush ? (
                <Card className="flex-1 gap-0 overflow-clip py-0">{children}</Card>
            ) : (
                <Card className="flex-1">
                    <CardContent>{children}</CardContent>
                </Card>
            )}
        </section>
    );
}

export function PanelSections({ children }: { children: ReactNode }) {
    return <div className="flex flex-col gap-10 pt-4">{children}</div>;
}

export function PanelColumns({
    children,
    stretch = false,
}: {
    children: ReactNode;
    stretch?: boolean;
}) {
    return (
        <div
            className={cn(
                "grid gap-x-panel-gap gap-y-10 xl:grid-cols-2",
                !stretch && "items-start",
            )}
        >
            {children}
        </div>
    );
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
    return (
        <div className="min-w-24">
            <div className="text-sm text-muted-foreground">{label}</div>
            <div className="text-base font-semibold tabular-nums">{value}</div>
        </div>
    );
}

export function errorMessage(error: unknown): string | undefined {
    if (!error) {
        return undefined;
    }
    return error instanceof Error ? error.message : String(error);
}

export function ErrorLine({
    error,
    onRetry,
    message: shown,
    stacked = false,
}: { error: unknown; onRetry?: () => unknown; message?: string; stacked?: boolean }) {
    const message = shown ?? errorMessage(error);
    if (!message) {
        return null;
    }
    return (
        <InlineError
            action={
                onRetry && <RetryButton retry={onRetry} label="Retry" primary={false} size="sm" />
            }
            details={errorDetails(error)}
            stacked={stacked}
        >
            {message}
        </InlineError>
    );
}

type PageWidth = "normal" | "wide" | "full";

const PAGE_WIDTH: Record<PageWidth, string> = {
    normal: "max-w-6xl",
    wide: "max-w-[96rem]",
    full: "",
};

export function pageFrame(width: PageWidth): string {
    return cn("mx-auto w-full px-6 pt-8", PAGE_WIDTH[width]);
}

export function Page({
    children,
    wide = false,
    fill = false,
}: {
    children: ReactNode;
    wide?: boolean;
    fill?: boolean;
}) {
    return (
        <div
            className={cn(
                pageFrame(wide ? "wide" : "normal"),
                "flex flex-col gap-4",
                fill ? "min-h-0 flex-1 pb-6" : "pb-12",
            )}
        >
            {children}
        </div>
    );
}

export function SkeletonPanel({
    children,
    flush = false,
}: { children: ReactNode; flush?: boolean }) {
    return (
        <Busy className="flex flex-col gap-4">
            <div className="flex items-center gap-2 text-lg">
                <Skeleton className="size-5 shrink-0 rounded-sm" />
                <SkeletonBar className="w-32" />
            </div>
            {flush ? (
                <Card className="flex-1 gap-0 overflow-clip py-0">{children}</Card>
            ) : (
                <Card className="flex-1">
                    <CardContent>{children}</CardContent>
                </Card>
            )}
        </Busy>
    );
}
