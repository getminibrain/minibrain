import { useRouterState } from "@tanstack/react-router";
import { Breadcrumbs, Busy, type Crumb, InfoTip, Skeleton } from "obp-ui";
import type { ReactNode } from "react";
import { SkeletonBar } from "~/components/Skeletons";
import { navEntryFor } from "~/components/navigation";

export type { Crumb };

export function PageHeader({
    title,
    caption,
    tip,
    actions,
    icon,
    badge,
    crumbs,
    subline,
}: {
    title: string;
    caption?: ReactNode;
    tip?: ReactNode;
    subline?: ReactNode;
    actions?: ReactNode;
    icon?: ReactNode;
    badge?: ReactNode;
    crumbs?: Crumb[];
}) {
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    const Icon = icon === undefined ? navEntryFor(pathname)?.icon : undefined;
    const titleRow = (
        <div className="flex min-w-0 items-center gap-x-3">
            <h1 className="flex min-w-0 items-center gap-3 text-3xl font-normal">
                <span className="truncate" title={title}>
                    {title}
                </span>
            </h1>
            {tip && (
                <InfoTip label={`About ${title.toLowerCase()}`} side="right">
                    {tip}
                </InfoTip>
            )}
            {badge && <div className="flex shrink-0 items-center">{badge}</div>}
        </div>
    );
    const captionLine = subline ? (
        <div className="flex min-h-6 min-w-0 items-center">{subline}</div>
    ) : (
        caption && <p className="text-base text-muted-foreground">{caption}</p>
    );
    const actionsBox = actions && (
        <div className="ml-auto flex min-h-8 shrink-0 items-center gap-2">{actions}</div>
    );
    return (
        <header className="flex flex-col gap-8 pb-3">
            <Breadcrumbs items={crumbs ?? [{ label: title }]} />
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div className="flex min-w-0 grow basis-48 items-center gap-4">
                    {icon ??
                        (Icon && (
                            <span
                                aria-hidden="true"
                                className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground"
                            >
                                <Icon className="size-6" />
                            </span>
                        ))}
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                        {titleRow}
                        {captionLine}
                    </div>
                </div>
                {actionsBox}
            </div>
        </header>
    );
}

export function PageHeaderSkeleton({ label, crumbs }: { label: string; crumbs: Crumb[] }) {
    return (
        <header className="flex flex-col gap-8 pb-3">
            <Breadcrumbs items={crumbs} />
            <Busy label={label} className="flex flex-wrap items-end justify-between gap-3">
                <div className="flex min-w-0 grow basis-48 items-center gap-4">
                    <Skeleton className="size-12 shrink-0 rounded-lg" />
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                        <SkeletonBar className="w-64 text-3xl" />
                        <SkeletonBar className="w-96 max-w-full" />
                    </div>
                </div>
                <div className="ml-auto flex min-h-8 shrink-0 items-center gap-2">
                    <Skeleton className="h-8 w-24" />
                    <Skeleton className="h-8 w-28" />
                </div>
            </Busy>
        </header>
    );
}
