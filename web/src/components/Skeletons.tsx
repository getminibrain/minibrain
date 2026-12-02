import { Busy, Skeleton, TableCell, TableRow, cn } from "obp-ui";

const KEYS = Array.from({ length: 24 }, (_, position) => `skeleton-${position}`);
const WIDTHS = ["w-3/5", "w-4/5", "w-1/2", "w-2/3", "w-2/5", "w-3/4", "w-1/3"];
const LABELS = ["w-24", "w-20", "w-28", "w-16", "w-24", "w-20"];
const TREE_DEPTHS = [0, 1, 1, 1, 0, 1, 1, 0, 1, 1];
const CHART_LINES = KEYS.slice(0, 5);
const CHART_TICKS = KEYS.slice(0, 6);

function keys(count: number): string[] {
    return KEYS.slice(0, count);
}

function widthAt(index: number): string {
    return WIDTHS[index % WIDTHS.length];
}

export function SkeletonBar({
    className,
    small = false,
}: {
    className?: string;
    small?: boolean;
}) {
    return (
        <span className={cn("flex h-lh shrink-0 items-center", small && "text-sm", className)}>
            <Skeleton className="h-[0.75em] w-full" />
        </span>
    );
}

function SkeletonLines({
    lines,
    offset,
    className,
}: {
    lines: number;
    offset: number;
    className?: string;
}) {
    return (
        <span className={cn("flex min-w-0 flex-col", className)}>
            {keys(lines).map((key, index) => (
                <SkeletonBar key={key} small={index > 0} className={widthAt(offset + index)} />
            ))}
        </span>
    );
}

export function SkeletonText({
    label,
    lines = 3,
    className,
}: {
    label?: string;
    lines?: number;
    className?: string;
}) {
    return (
        <Busy label={label} className={cn("flex flex-col", className)}>
            {keys(lines).map((key, index) => (
                <SkeletonBar
                    key={key}
                    className={lines > 1 && index === lines - 1 ? "w-2/5" : widthAt(index + 1)}
                />
            ))}
        </Busy>
    );
}

export function SkeletonFacts({
    label,
    rows = 4,
    className,
}: {
    label?: string;
    rows?: number;
    className?: string;
}) {
    return (
        <Busy label={label} className={className}>
            <div className="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-6 gap-y-1.5">
                {keys(rows).map((key, index) => (
                    <div key={key} className="contents">
                        <SkeletonBar className={LABELS[index % LABELS.length]} />
                        <SkeletonBar className={widthAt(index)} />
                    </div>
                ))}
            </div>
        </Busy>
    );
}

export function SkeletonStats({
    label,
    count = 4,
    className,
}: {
    label?: string;
    count?: number;
    className?: string;
}) {
    return (
        <Busy label={label} className={cn("flex flex-wrap gap-x-8 gap-y-3", className)}>
            {keys(count).map((key, index) => (
                <div key={key} className="flex min-w-24 flex-col">
                    <SkeletonBar small className={LABELS[index % LABELS.length]} />
                    <SkeletonBar className="w-12" />
                </div>
            ))}
        </Busy>
    );
}

export function SkeletonChart({
    label,
    height,
    className,
}: {
    label?: string;
    height: number | string;
    className?: string;
}) {
    return (
        <Busy
            label={label}
            className={cn("grid grid-rows-[1fr_auto] gap-1 text-sm", className)}
            style={{ height }}
        >
            <div className="flex flex-col justify-between">
                {CHART_LINES.map((key) => (
                    <div key={key} className="flex h-lh items-center gap-3">
                        <Skeleton className="h-[0.75em] w-8 shrink-0" />
                        <Skeleton className="h-px flex-1 rounded-none" />
                    </div>
                ))}
            </div>
            <div className="flex justify-between pr-6 pl-11">
                {CHART_TICKS.map((key) => (
                    <SkeletonBar key={key} className="w-10" />
                ))}
            </div>
        </Busy>
    );
}

export function SkeletonCards({
    label,
    count = 3,
    lines = 2,
    className,
    cardClassName,
}: {
    label?: string;
    count?: number;
    lines?: number;
    className?: string;
    cardClassName?: string;
}) {
    return (
        <Busy label={label} className={cn("grid gap-3", className)}>
            {keys(count).map((key, index) => (
                <div
                    key={key}
                    className={cn(
                        "flex flex-col gap-2 rounded-xl border bg-card p-panel",
                        cardClassName,
                    )}
                >
                    <SkeletonBar className={cn("text-lg", LABELS[index % LABELS.length])} />
                    <SkeletonLines lines={lines} offset={index} className="text-sm" />
                </div>
            ))}
        </Busy>
    );
}

export type SkeletonColumn = "dot" | "icon" | "avatar" | "fill" | (string & {});

function Column({ column, lines, row }: { column: SkeletonColumn; lines: number; row: number }) {
    if (column === "dot") {
        return <Skeleton className="size-3 shrink-0 rounded-full" />;
    }
    if (column === "icon") {
        return <Skeleton className="size-4 shrink-0 rounded-sm" />;
    }
    if (column === "avatar") {
        return <Skeleton className="size-8 shrink-0 rounded-lg" />;
    }
    if (column === "fill") {
        return <SkeletonLines lines={lines} offset={row * 2} className="flex-1" />;
    }
    return <SkeletonBar className={column} />;
}

export function SkeletonRows({
    label,
    rows = 3,
    lines = 1,
    columns = ["fill"],
    className,
    rowClassName = "px-4 py-2.5",
}: {
    label?: string;
    rows?: number;
    lines?: number;
    columns?: SkeletonColumn[];
    className?: string;
    rowClassName?: string;
}) {
    return (
        <Busy label={label} className={cn("flex flex-col divide-y", className)}>
            {keys(rows).map((key, row) => (
                <div key={key} className={cn("flex min-w-0 items-center gap-3", rowClassName)}>
                    {columns.map((column, index) => (
                        <Column key={KEYS[index]} column={column} lines={lines} row={row} />
                    ))}
                </div>
            ))}
        </Busy>
    );
}

export function SkeletonTree({
    label,
    rows = TREE_DEPTHS.length,
    className,
}: {
    label?: string;
    rows?: number;
    className?: string;
}) {
    return (
        <Busy label={label} className={cn("flex flex-col", className)}>
            {keys(rows).map((key, row) => (
                <div
                    key={key}
                    className={cn(
                        "flex h-8 items-center gap-2 px-2",
                        TREE_DEPTHS[row % TREE_DEPTHS.length] > 0 && "pl-8",
                    )}
                >
                    <Skeleton className="size-4 shrink-0 rounded-sm" />
                    <SkeletonBar className={widthAt(row + 2)} />
                </div>
            ))}
        </Busy>
    );
}

export function SkeletonTableRows({
    label,
    columns,
    rows = 3,
    lines = 1,
    cellClassName,
}: {
    label: string;
    columns: SkeletonColumn[];
    rows?: number;
    lines?: number;
    cellClassName?: string;
}) {
    return keys(rows).map((key, row) => (
        <TableRow key={key} aria-busy="true" className="hover:bg-transparent">
            {columns.map((column, index) => (
                <TableCell key={KEYS[index]} className={cellClassName}>
                    {row === 0 && index === 0 && <output className="sr-only">{label}</output>}
                    {column === "" ? null : <Column column={column} lines={lines} row={row} />}
                </TableCell>
            ))}
        </TableRow>
    ));
}

export function SkeletonFields({
    label,
    fields,
}: {
    label?: string;
    fields: ("input" | "area")[];
}) {
    return (
        <Busy label={label} className="flex flex-col gap-field">
            {fields.map((field, index) => (
                <div key={KEYS[index]} className="flex flex-col gap-label">
                    <SkeletonBar className={LABELS[index % LABELS.length]} />
                    <Skeleton className={field === "area" ? "h-40" : "h-8"} />
                </div>
            ))}
        </Busy>
    );
}

export function SkeletonTabs({ tabs = 6 }: { tabs?: number }) {
    return (
        <Busy className="flex h-9 items-center gap-1 border-b">
            {keys(tabs).map((key, index) => (
                <span key={key} className="flex px-3.5">
                    <SkeletonBar className={LABELS[(index + 3) % LABELS.length]} />
                </span>
            ))}
        </Busy>
    );
}

export function SkeletonPlate({ label }: { label: string }) {
    return (
        <Busy
            label={label}
            className="flex min-h-[min(28rem,60vh)] w-full flex-col items-center justify-center rounded-xl border bg-card p-panel"
        >
            <div className="flex w-full max-w-md flex-col items-center">
                <Skeleton className="mb-3 size-6 rounded-sm" />
                <SkeletonBar className="w-48 text-lg" />
                <SkeletonBar className="mt-1 w-80 max-w-full" />
                <div className="mt-5 flex gap-2">
                    <Skeleton className="h-8 w-28" />
                    <Skeleton className="h-8 w-24" />
                </div>
            </div>
        </Busy>
    );
}

export function SkeletonRecords({ label, rows = 8 }: { label?: string; rows?: number }) {
    return (
        <SkeletonRows
            label={label}
            rows={rows}
            columns={["icon", "w-6", "fill"]}
            className="divide-y-0 font-mono text-sm"
            rowClassName="h-9 px-3"
        />
    );
}

export function SkeletonDetail({ label, className }: { label: string; className?: string }) {
    return (
        <Busy label={label} className={cn("flex flex-col gap-6", className)}>
            <div className="flex flex-col gap-0.5">
                <SkeletonBar className="w-40 text-2xl" />
                <SkeletonBar className="w-96 max-w-full" />
            </div>
            <SkeletonStats />
            <SkeletonRows
                rows={6}
                lines={2}
                columns={["icon", "fill", "w-24"]}
                className="rounded-lg border"
            />
        </Busy>
    );
}
