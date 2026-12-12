import {
    IconAlertTriangle,
    IconArrowAutofitContent,
    IconArrowAutofitWidth,
    IconChecklist,
    IconFoldDown,
    IconFoldUp,
    IconListDetails,
    IconMessages,
    IconTable,
} from "@tabler/icons-react";
import {
    Button,
    RecordList,
    SegmentedTabs,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { ErrorLine, FLUSH_GRID } from "~/components/Section";
import { SkeletonBar, SkeletonRecords } from "~/components/Skeletons";
import { count } from "~/lib/format";

export type View = "records" | "table" | "example" | "quality";

const VIEWS: { key: View; label: string; icon: ReactNode }[] = [
    { key: "records", label: "Records", icon: <IconListDetails /> },
    { key: "table", label: "Table", icon: <IconTable /> },
    { key: "example", label: "Transcripts", icon: <IconMessages /> },
    { key: "quality", label: "Quality", icon: <IconChecklist /> },
];

type ViewTab = { key: View; label: string; icon: ReactNode; badge?: number };

const SWITCH_SIZES = {
    head: ["hidden shrink-0 @min-[28rem]/head:inline-flex", "shrink-0 @min-[28rem]/head:hidden"],
    foot: ["hidden shrink-0 @min-[46rem]/foot:inline-flex", "shrink-0 @min-[46rem]/foot:hidden"],
};

function ViewSwitch({
    views,
    active,
    onSelect,
    place = "head",
}: {
    views: ViewTab[];
    active: View;
    onSelect: (view: View) => void;
    place?: keyof typeof SWITCH_SIZES;
}) {
    const [wide, narrow] = SWITCH_SIZES[place];
    return (
        <>
            <span className={wide}>
                <SegmentedTabs
                    size="sm"
                    tabs={views}
                    active={active}
                    onSelect={(key) => onSelect(key as View)}
                />
            </span>
            <span className={narrow}>
                <Select value={active} onValueChange={(next) => next && onSelect(next as View)}>
                    <SelectTrigger aria-label="Preview view" className="w-40">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {views.map((item) => (
                            <SelectItem key={item.key} value={item.key}>
                                {item.badge ? `${item.label} (${count(item.badge)})` : item.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </span>
        </>
    );
}

function ExpandAll({
    total,
    open,
    onOpenChange,
}: {
    total: number;
    open: number[];
    onOpenChange: (open: number[]) => void;
}) {
    const all = total > 0 && open.length >= total;
    const label = all ? "Collapse all" : "Expand all";
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon"
                    aria-label={label}
                    disabled={total === 0}
                    onClick={() =>
                        onOpenChange(all ? [] : Array.from({ length: total }, (_, index) => index))
                    }
                >
                    {all ? <IconFoldUp /> : <IconFoldDown />}
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

const LONG_DETAIL = 240;

const WIDTH_KEY = "minibrain.data.recordsWidth";

function storedNarrow(): boolean {
    try {
        return window.localStorage.getItem(WIDTH_KEY) === "readable";
    } catch {
        return false;
    }
}

function useReadingWidth(): [boolean, (narrow: boolean) => void] {
    const [narrow, setNarrow] = useState(storedNarrow);
    const choose = (next: boolean) => {
        setNarrow(next);
        try {
            window.localStorage.setItem(WIDTH_KEY, next ? "readable" : "full");
        } catch {
            return;
        }
    };
    return [narrow, choose];
}

function WidthToggle({
    narrow,
    onChange,
}: { narrow: boolean; onChange: (narrow: boolean) => void }) {
    const label = narrow ? "Full width" : "Readable width";
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon"
                    aria-label={label}
                    onClick={() => onChange(!narrow)}
                >
                    {narrow ? <IconArrowAutofitWidth /> : <IconArrowAutofitContent />}
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

function QueryFailed({ detail }: { detail: string }) {
    const [whole, setWhole] = useState(false);
    const long = detail.length > LONG_DETAIL || detail.split("\n").length > 4;
    return (
        <div role="alert" className="grid min-h-0 flex-1 place-items-center overflow-y-auto p-6">
            <div className="flex w-full max-w-2xl flex-col items-center gap-3">
                <span className="flex size-10 items-center justify-center rounded-lg border border-destructive/40 text-destructive">
                    <IconAlertTriangle className="size-5" />
                </span>
                <p className="font-medium">The query failed</p>
                <div className="flex w-full flex-col items-start gap-1.5 rounded-lg border border-destructive/40 bg-destructive/5 px-4 py-3">
                    <p
                        className={cn(
                            "w-full text-left text-base break-words whitespace-pre-wrap text-foreground",
                            long && !whole && "line-clamp-4",
                        )}
                    >
                        {detail}
                    </p>
                    {long && (
                        <Button
                            variant="link"
                            size="sm"
                            className="h-auto p-0 text-sm"
                            onClick={() => setWhole(!whole)}
                        >
                            {whole ? "Show less" : "Show all"}
                        </Button>
                    )}
                </div>
            </div>
        </div>
    );
}

export function RowsPreview({
    records,
    total,
    loading,
    error,
    errorText,
    errorElsewhere,
    onRetry,
    table,
    example,
    marked,
    summary,
    empty,
    onMore,
    loadingMore = false,
    counting = false,
    strip,
    idle = false,
    quality,
    qualityBadge,
    view: shownView,
    onView,
    bar,
    controlsBelow = false,
}: {
    records: unknown[];
    total: number | null | undefined;
    loading: boolean;
    error: unknown;
    errorText?: string;
    errorElsewhere?: string;
    onRetry?: () => unknown;
    table: ReactNode;
    example?: ReactNode;
    marked?: string[];
    summary?: (record: unknown) => ReactNode;
    empty: string;
    onMore?: () => void;
    loadingMore?: boolean;
    counting?: boolean;
    strip?: ReactNode;
    idle?: boolean;
    quality?: ReactNode;
    qualityBadge?: number;
    view?: View;
    onView?: (view: View) => void;
    bar?: ReactNode;
    controlsBelow?: boolean;
}) {
    const [ownView, setOwnView] = useState<View>("records");
    const view = shownView ?? ownView;
    const setView = onView ?? setOwnView;
    const [open, setOpen] = useState<number[]>([0]);
    const [narrow, setNarrow] = useReadingWidth();
    const views: ViewTab[] = VIEWS.filter(
        (item) =>
            (item.key !== "example" || example !== undefined) &&
            (item.key !== "quality" || quality !== undefined),
    ).map((item) =>
        item.key === "quality" && qualityBadge ? { ...item, badge: qualityBadge } : item,
    );
    const active =
        (view === "example" && !example) || (view === "quality" && !quality) ? "records" : view;
    const failed = Boolean(error) && records.length === 0;
    const rowsShown = active === "records" || active === "table";
    const whole = total === null || total === undefined || total <= records.length;
    const shown = `${count(records.length)} ${records.length === 1 ? "row" : "rows"}`;
    const status = idle
        ? "Not run"
        : loading
          ? ""
          : counting
            ? `${shown} shown · counting…`
            : whole
              ? shown
              : `First ${count(records.length)} of ${count(total)} rows`;
    const partly = loading
        ? ""
        : counting
          ? `${shown} shown · counting…`
          : whole
            ? ""
            : `First ${count(records.length)} shown`;
    return (
        <section aria-label="Preview" className="flex min-h-96 min-w-0 flex-1 flex-col">
            {!controlsBelow && (
                <div className="@container/head flex h-12 shrink-0 items-center gap-2 border-b px-3">
                    <ViewSwitch views={views} active={active} onSelect={setView} />
                    {active === "records" && (
                        <span className="ml-auto">
                            <ExpandAll total={records.length} open={open} onOpenChange={setOpen} />
                        </span>
                    )}
                </div>
            )}
            {bar && active !== "example" && (
                <div className="flex min-h-9 shrink-0 items-center gap-3 border-b bg-secondary px-3 text-sm">
                    {bar}
                </div>
            )}
            {Boolean(error) && active !== "quality" && !errorElsewhere && (
                <div className="border-b px-3 py-2">
                    <ErrorLine error={error} message={errorText} onRetry={onRetry} />
                </div>
            )}
            {Boolean(error) && active !== "quality" && errorElsewhere && !failed && (
                <div className="flex min-h-9 shrink-0 items-center gap-2 border-b px-3 text-sm text-destructive">
                    <IconAlertTriangle className="size-4 shrink-0" />
                    <span className="min-w-0 truncate">
                        The query failed, so these rows are from the last run. {errorElsewhere}
                    </span>
                </div>
            )}
            {failed && active !== "quality" && errorElsewhere ? (
                <QueryFailed detail={errorElsewhere} />
            ) : failed && rowsShown ? (
                <div className="min-h-0 flex-1" />
            ) : active === "table" ? (
                <div className={`flex min-h-0 flex-1 flex-col ${FLUSH_GRID}`}>{table}</div>
            ) : (
                <div className="min-h-0 flex-1 overflow-y-auto">
                    {active === "quality" ? (
                        quality
                    ) : active === "example" ? (
                        example
                    ) : loading ? (
                        <SkeletonRecords label="Loading rows" />
                    ) : (
                        <div className={cn(controlsBelow && narrow && "max-w-3xl")}>
                            <RecordList
                                records={records}
                                open={open}
                                onOpenChange={setOpen}
                                marked={marked}
                                summary={summary}
                                empty={empty}
                            />
                        </div>
                    )}
                </div>
            )}
            {strip && (
                <div
                    className={cn(
                        "flex shrink-0 items-center gap-3 border-t px-3 text-sm tabular-nums",
                        controlsBelow ? "@container/foot h-11 pr-1.5" : "h-8",
                    )}
                >
                    <div className="flex min-w-0 flex-1 items-center gap-x-4 overflow-hidden whitespace-nowrap">
                        {strip}
                    </div>
                    {rowsShown && !failed && partly && (
                        <span className="shrink-0 text-muted-foreground">{partly}</span>
                    )}
                    {rowsShown && !failed && onMore && !loading && !whole && (
                        <Button
                            variant="link"
                            size="sm"
                            className="h-auto shrink-0 px-0"
                            loading={loadingMore}
                            onClick={onMore}
                        >
                            Show more
                        </Button>
                    )}
                    {controlsBelow && (
                        <span className="flex shrink-0 items-center gap-1">
                            {active === "records" && (
                                <>
                                    <WidthToggle narrow={narrow} onChange={setNarrow} />
                                    <ExpandAll
                                        total={records.length}
                                        open={open}
                                        onOpenChange={setOpen}
                                    />
                                </>
                            )}
                            <ViewSwitch
                                views={views}
                                active={active}
                                onSelect={setView}
                                place="foot"
                            />
                        </span>
                    )}
                </div>
            )}
            {!strip && (controlsBelow || (rowsShown && !failed)) && (
                <div
                    className={cn(
                        "flex shrink-0 items-center gap-3 border-t px-3 text-sm text-muted-foreground tabular-nums",
                        controlsBelow ? "@container/foot h-11 pr-1.5" : "h-9",
                    )}
                >
                    {rowsShown && !failed && (
                        <>
                            {loading && !idle ? (
                                <SkeletonBar className="w-24" />
                            ) : (
                                <span className="truncate">{status}</span>
                            )}
                            {onMore && !loading && !whole && (
                                <Button
                                    variant="link"
                                    size="sm"
                                    className="h-auto px-0"
                                    loading={loadingMore}
                                    onClick={onMore}
                                >
                                    Show more
                                </Button>
                            )}
                        </>
                    )}
                    {controlsBelow && (
                        <span className="ml-auto flex shrink-0 items-center gap-1 text-foreground">
                            {active === "records" && (
                                <>
                                    <WidthToggle narrow={narrow} onChange={setNarrow} />
                                    <ExpandAll
                                        total={records.length}
                                        open={open}
                                        onOpenChange={setOpen}
                                    />
                                </>
                            )}
                            <ViewSwitch
                                views={views}
                                active={active}
                                onSelect={setView}
                                place="foot"
                            />
                        </span>
                    )}
                </div>
            )}
        </section>
    );
}
