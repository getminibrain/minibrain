import { IconListDetails, IconTags, IconTool } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    DataGrid,
    MarkdownDiff,
    SearchInput,
    SegmentedTabs,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    cn,
    useDebounced,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type ChangeKind,
    type ChangedRow,
    type DatasetVersionDiff,
    type DatasetVersionInfo,
    useChangedRows,
} from "~/api/dataQueries";
import { SectionError } from "~/components/ErrorState";
import { PanelSection } from "~/components/Section";
import { StatusText, type Tone } from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { SEARCH_DELAY_MS } from "~/lib/useDebounced";
import type { ColumnChange } from "./SchemaChange";
import { typeWord } from "./columnTypes";
import { type AppliedStep, STEP_TITLES } from "./steps";

type Shift = DatasetVersionDiff["labels"][number];
type Filter = "all" | ChangeKind;

export function signed(value: number): string {
    if (value === 0) {
        return "0";
    }
    return value > 0 ? `+${count(value)}` : `−${count(Math.abs(value))}`;
}

export function tag(datasetVersion: DatasetVersionInfo): string {
    return `v${datasetVersion.number ?? datasetVersion.base_number ?? "–"}`;
}

function byChange(left: Shift, right: Shift): number {
    const size = Math.abs(right.after - right.before) - Math.abs(left.after - left.before);
    return size !== 0 ? size : left.label.localeCompare(right.label);
}

function ShiftBar({ change, widest }: { change: number; widest: number }) {
    const share = widest === 0 ? 0 : (Math.abs(change) / widest) * 50;
    return (
        <div aria-hidden="true" className="relative h-2 w-full min-w-24">
            <div className="absolute inset-y-0 left-1/2 w-px bg-border" />
            {change !== 0 && (
                <div
                    className={cn(
                        "absolute inset-y-0",
                        change > 0 ? "left-1/2 bg-success" : "right-1/2 bg-destructive",
                    )}
                    style={{ width: `${share}%` }}
                />
            )}
        </div>
    );
}

function LabelName({ shift }: { shift: Shift }) {
    return (
        <span className="flex min-w-0 items-center gap-2">
            <span className="truncate font-mono" title={shift.label}>
                {shift.label}
            </span>
            {shift.before === 0 && <Badge variant="success">New</Badge>}
            {shift.after === 0 && <Badge variant="neutral">Gone</Badge>}
        </span>
    );
}

export function LabelShifts({
    diff,
    from,
    to,
}: {
    diff: DatasetVersionDiff;
    from: DatasetVersionInfo;
    to: DatasetVersionInfo;
}) {
    const shifts = [...diff.labels].sort(byChange);
    const widest = Math.max(0, ...shifts.map((item) => Math.abs(item.after - item.before)));
    return (
        <PanelSection
            icon={IconTags}
            title="Rows per label"
            description="Largest change first. Rows with an empty input or label are left out."
            flush
        >
            {shifts.length === 0 ? (
                <p className="p-panel text-muted-foreground">Neither version has labelled rows.</p>
            ) : (
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead>Label</TableHead>
                            <TableHead className="text-right">{tag(from)}</TableHead>
                            <TableHead className="text-right">{tag(to)}</TableHead>
                            <TableHead className="text-right">Change</TableHead>
                            <TableHead className="w-1/4">
                                <span className="sr-only">Change, drawn</span>
                            </TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {shifts.map((shift) => (
                            <TableRow key={shift.label}>
                                <TableCell className="max-w-64">
                                    <LabelName shift={shift} />
                                </TableCell>
                                <TableCell className="text-right">{count(shift.before)}</TableCell>
                                <TableCell className="text-right">{count(shift.after)}</TableCell>
                                <TableCell
                                    className={cn(
                                        "text-right",
                                        shift.after === shift.before && "text-muted-foreground",
                                    )}
                                >
                                    {signed(shift.after - shift.before)}
                                </TableCell>
                                <TableCell>
                                    <ShiftBar change={shift.after - shift.before} widest={widest} />
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            )}
        </PanelSection>
    );
}

type StepChange = {
    name: AppliedStep["step"];
    before?: AppliedStep;
    after?: AppliedStep;
};

type StepState = "added" | "removed" | "changed" | "same";

const STEP_TONE: Record<StepState, [Tone, string]> = {
    added: ["success", "Added"],
    removed: ["destructive", "Removed"],
    changed: ["info", "Changed"],
    same: ["neutral", "Same"],
};

function stepState({ before, after }: StepChange): StepState {
    if (!before) {
        return "added";
    }
    if (!after) {
        return "removed";
    }
    const same =
        before.detail === after.detail &&
        before.rows_in === after.rows_in &&
        before.rows_out === after.rows_out;
    return same ? "same" : "changed";
}

function stepChanges(from: DatasetVersionInfo, to: DatasetVersionInfo): StepChange[] {
    const before = from.steps ?? [];
    const after = to.steps ?? [];
    const names = [
        ...after.map((step) => step.step),
        ...before.map((step) => step.step).filter((name) => !after.some((s) => s.step === name)),
    ];
    return names.map((name) => ({
        name,
        before: before.find((step) => step.step === name),
        after: after.find((step) => step.step === name),
    }));
}

function effect(step: AppliedStep): string {
    return `${count(step.rows_in)} → ${count(step.rows_out)} rows. ${step.detail}`;
}

function StepLine({ change, from, to }: { change: StepChange; from: string; to: string }) {
    const state = stepState(change);
    const [tone, label] = STEP_TONE[state];
    const sides: [string, AppliedStep | undefined][] =
        state === "same"
            ? [["Both", change.after]]
            : [
                  [from, change.before],
                  [to, change.after],
              ];
    const lines = sides.filter((side): side is [string, AppliedStep] => side[1] !== undefined);
    return (
        <li className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0">
            <div className="flex items-center justify-between gap-3">
                <span className="font-medium">{STEP_TITLES[change.name]}</span>
                <StatusText tone={tone}>{label}</StatusText>
            </div>
            <dl className="grid grid-cols-[3rem_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-sm">
                {lines.map(([version, step]) => (
                    <div key={version} className="contents">
                        <dt className="text-muted-foreground tabular-nums">{version}</dt>
                        <dd className="text-muted-foreground tabular-nums">{effect(step)}</dd>
                    </div>
                ))}
            </dl>
        </li>
    );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
    return (
        <section className="flex min-w-0 flex-col gap-2">
            <h3 className="font-semibold">{title}</h3>
            {children}
        </section>
    );
}

function sampleShort(datasetVersion: DatasetVersionInfo): string {
    const { sample } = datasetVersion;
    return sample ? `${count(sample.rows)} of ${count(sample.total)} sampled` : "All rows";
}

function MadeFacts({ from, to }: { from: DatasetVersionInfo; to: DatasetVersionInfo }) {
    const rows: [string, string, string][] = [
        ["Sources", count(from.sources ?? 0), count(to.sources ?? 0)],
        ["Rows kept", sampleShort(from), sampleShort(to)],
    ];
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>
                        <span className="sr-only">Fact</span>
                    </TableHead>
                    <TableHead>{tag(from)}</TableHead>
                    <TableHead>{tag(to)}</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {rows.map(([label, before, after]) => (
                    <TableRow key={label}>
                        <TableCell className="text-muted-foreground">{label}</TableCell>
                        <TableCell>{before}</TableCell>
                        <TableCell className={cn(before !== after && "font-semibold")}>
                            {after}
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

function QueryDiff({ from, to }: { from: DatasetVersionInfo; to: DatasetVersionInfo }) {
    if (!from.sql || !to.sql) {
        return (
            <p className="text-muted-foreground">
                {`${!from.sql ? tag(from) : tag(to)} does not keep its query.`}
            </p>
        );
    }
    if (from.sql.trim() === to.sql.trim()) {
        return <p className="text-muted-foreground">Both were saved with the same query.</p>;
    }
    return (
        <MarkdownDiff
            original={from.sql}
            value={to.sql}
            maxLines={18}
            className="font-mono"
            aria-label={`Query of ${tag(from)} against ${tag(to)}`}
        />
    );
}

const COLUMN_TONE: Record<ColumnChange["change"], [Tone, string]> = {
    added: ["success", "New"],
    removed: ["destructive", "Gone"],
    retyped: ["warning", "Type changed"],
};

function TypeCell({ type }: { type: string | null | undefined }) {
    return type ? (
        <span title={type}>{typeWord(type)}</span>
    ) : (
        <span className="text-muted-foreground">–</span>
    );
}

function ColumnChanges({
    from,
    to,
    columns,
}: {
    from: DatasetVersionInfo;
    to: DatasetVersionInfo;
    columns: ColumnChange[] | null | undefined;
}) {
    if (!columns) {
        return (
            <p className="text-muted-foreground">
                {"One of them was saved before versions recorded their sources' columns."}
            </p>
        );
    }
    if (columns.length === 0) {
        return <p className="text-muted-foreground">Both read the same source columns.</p>;
    }
    const tables = new Set(columns.map((item) => item.table));
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Column</TableHead>
                    <TableHead>{tag(from)}</TableHead>
                    <TableHead>{tag(to)}</TableHead>
                    <TableHead>Change</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {columns.map((item) => {
                    const [tone, label] = COLUMN_TONE[item.change];
                    return (
                        <TableRow key={`${item.table}.${item.column}`}>
                            <TableCell>
                                <span className="font-mono">
                                    {tables.size > 1 ? `${item.table}.${item.column}` : item.column}
                                </span>
                                {item.used && (
                                    <span className="text-sm text-muted-foreground">
                                        {` · read by ${tag(to)}`}
                                    </span>
                                )}
                            </TableCell>
                            <TableCell>
                                <TypeCell type={item.before} />
                            </TableCell>
                            <TableCell>
                                <TypeCell type={item.after} />
                            </TableCell>
                            <TableCell>
                                <StatusText tone={tone}>{label}</StatusText>
                            </TableCell>
                        </TableRow>
                    );
                })}
            </TableBody>
        </Table>
    );
}

export function HowMade({
    from,
    to,
    columns,
}: {
    from: DatasetVersionInfo;
    to: DatasetVersionInfo;
    columns: ColumnChange[] | null | undefined;
}) {
    const steps = stepChanges(from, to);
    return (
        <PanelSection
            icon={IconTool}
            title="How they were made"
            description={`The query, the source columns and the built-in steps, ${tag(from)} against ${tag(to)}.`}
        >
            <div className="flex flex-col gap-6">
                <Part title="Query">
                    <QueryDiff from={from} to={to} />
                </Part>
                <Part title="Source columns">
                    <ColumnChanges from={from} to={to} columns={columns} />
                </Part>
                <Part title="Steps">
                    {steps.length === 0 ? (
                        <p className="text-muted-foreground">
                            Neither ran a step. The rows are as the query returned them.
                        </p>
                    ) : (
                        <ul className="flex flex-col divide-y">
                            {steps.map((change) => (
                                <StepLine
                                    key={change.name}
                                    change={change}
                                    from={tag(from)}
                                    to={tag(to)}
                                />
                            ))}
                        </ul>
                    )}
                </Part>
                <Part title="Sources and rows">
                    <MadeFacts from={from} to={to} />
                </Part>
            </div>
        </PanelSection>
    );
}

const CHANGE_TONE: Record<ChangeKind, [Tone, string]> = {
    added: ["success", "Added"],
    removed: ["destructive", "Removed"],
    relabelled: ["info", "Relabelled"],
};

function Clamp({ text }: { text: string }) {
    return <span className="line-clamp-2 whitespace-normal">{text}</span>;
}

function LabelCell({ value }: { value: string | null | undefined }) {
    return value ? (
        <span className="font-mono">{value}</span>
    ) : (
        <span className="text-muted-foreground">–</span>
    );
}

function rowColumns(from: string, to: string): ColumnDef<ChangedRow, unknown>[] {
    return [
        {
            id: "change",
            header: "Change",
            meta: {
                description:
                    "Whether the row was added, removed or relabelled between the two versions.",
            },
            cell: ({ row }) => {
                const [tone, label] = CHANGE_TONE[row.original.change];
                return <StatusText tone={tone}>{label}</StatusText>;
            },
        },
        {
            id: "input",
            header: "Input",
            meta: { description: "The row's input." },
            cell: ({ row }) => <Clamp text={row.original.input} />,
        },
        {
            id: "before",
            header: `Label in ${from}`,
            meta: { description: `The row's label in ${from}; – when the row is not in it.` },
            cell: ({ row }) => <LabelCell value={row.original.before} />,
        },
        {
            id: "after",
            header: `Label in ${to}`,
            meta: { description: `The row's label in ${to}; – when the row is not in it.` },
            cell: ({ row }) => <LabelCell value={row.original.after} />,
        },
    ];
}

const KINDS: Record<Filter, ChangeKind[]> = {
    all: ["added", "removed", "relabelled"],
    added: ["added"],
    removed: ["removed"],
    relabelled: ["relabelled"],
};

const EMPTY: Record<Filter, string> = {
    all: "No row changed: both versions hold the same inputs with the same labels.",
    added: "No row was added.",
    removed: "No row was removed.",
    relabelled: "No row changed its label.",
};

export function ChangedRows({
    diff,
    from,
    to,
}: {
    diff: DatasetVersionDiff;
    from: DatasetVersionInfo;
    to: DatasetVersionInfo;
}) {
    const [filter, setFilter] = useState<Filter>("all");
    const [search, setSearch] = useState("");
    const query = useDebounced(search.trim(), SEARCH_DELAY_MS);
    const list = useChangedRows(from.id, to.id, KINDS[filter], query);
    const counts = query ? list.counts : diff;
    const all = counts ? counts.added + counts.removed + counts.relabelled : undefined;
    const tabs = [
        { key: "all", label: "All", badge: all === undefined ? undefined : count(all) },
        ...(["added", "removed", "relabelled"] as const).map((kind) => ({
            key: kind,
            label: CHANGE_TONE[kind][1],
            badge: counts ? count(counts[kind]) : undefined,
        })),
    ];
    return (
        <PanelSection
            icon={IconListDetails}
            title="Changed rows"
            description="Added, removed and relabelled rows, matched by their input."
            tip="Rows match by their input after trimming spaces; rows with an empty input or label are left out. A relabelled row keeps its input and has a new label."
            actions={
                <>
                    <SearchInput
                        aria-label="Search changed rows"
                        placeholder="Search inputs and labels…"
                        value={search}
                        onValueChange={setSearch}
                        className="w-72"
                    />
                    <SegmentedTabs
                        tabs={tabs}
                        active={filter}
                        onSelect={(key) => setFilter(key as Filter)}
                    />
                </>
            }
            flush
        >
            <DataGrid
                columns={rowColumns(tag(from), tag(to))}
                rows={list.rows}
                getRowId={(row) => `${row.change}:${row.input}`}
                loading={list.isLoading}
                loadingLabel="Loading rows"
                sortable={false}
                hasMore={list.hasMore}
                loadingMore={list.loadingMore}
                onLoadMore={list.loadMore}
                total={list.total}
                empty={
                    list.error ? (
                        <SectionError error={list.error} retry={list.retry} />
                    ) : query ? (
                        <p className="text-muted-foreground">
                            {`No ${filter === "all" ? "changed" : CHANGE_TONE[filter][1].toLowerCase()} row matches “${query}”.`}
                        </p>
                    ) : (
                        <p className="text-muted-foreground">{EMPTY[filter]}</p>
                    )
                }
            />
        </PanelSection>
    );
}
