import {
    IconAlertCircle,
    IconAlertTriangle,
    IconCircleCheck,
    IconEye,
    IconInfoCircle,
    IconX,
} from "@tabler/icons-react";
import {
    Button,
    InfoTip,
    Link,
    NumberField,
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
import { type ReactNode, useState } from "react";
import { usePerson } from "~/api/authQueries";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import type { Tone } from "~/components/models/StatusText";
import { allows } from "~/lib/access";
import { count } from "~/lib/format";
import { keyedByText, useDismiss } from "./Checks";
import { PersonalDataReport, hasPersonalReport } from "./PersonalData";
import {
    type Cleanup,
    type Step,
    conflictsStep,
    longStep,
    perLabelStep,
    personalStep,
    rareStep,
} from "./cleanup";

type CheckInfo = components["schemas"]["CheckInfo"];
type QueryShape = components["schemas"]["QueryShapeInfo"];
type DataSettings = components["schemas"]["DataSettings"];

export type Finding = CheckInfo & {
    rows: number;
    handled: boolean;
    columns: string[];
    table: string[][];
};

export type Limits = {
    minLabelRows: number;
    majorityShare: number;
    longTokens: number;
    charsPerToken: number;
};

export function limitsOf(settings: DataSettings | undefined): Limits | null {
    if (!settings) {
        return null;
    }
    const { min_label_rows, majority_share, long_tokens, chars_per_token } = settings;
    if (
        min_label_rows === undefined ||
        majority_share === undefined ||
        long_tokens === undefined ||
        chars_per_token === undefined
    ) {
        return null;
    }
    return {
        minLabelRows: min_label_rows,
        majorityShare: majority_share,
        longTokens: long_tokens,
        charsPerToken: chars_per_token,
    };
}

function findingOf(check: CheckInfo): Finding {
    return {
        ...check,
        rows: check.rows ?? 0,
        handled: check.handled ?? false,
        columns: check.columns ?? [],
        table: check.table ?? [],
    };
}

export type Fix = { label: string; done: string; cleanup: Partial<Cleanup>; step: Step };

export type FixEffect = { done: string; before: number; after: number | null };

const SHOWN = new Set(["duplicates", "conflicts", "balance", "length", "personal_data"]);
const RANK: Record<CheckInfo["status"], number> = {
    blocked: 0,
    warning: 1,
    skipped: 3,
    off: 4,
    ok: 5,
};

function percent(share: number): string {
    return `${(share * 100).toFixed(share < 0.1 ? 1 : 0)}%`;
}

function rowsText(value: number): string {
    return `${count(value)} ${value === 1 ? "row" : "rows"}`;
}

function rank(check: Finding): number {
    return RANK[check.status] + (check.status === "warning" && check.handled ? 1 : 0);
}

function openFindings(checks: CheckInfo[]): Finding[] {
    return checks
        .map(findingOf)
        .filter(
            (check) =>
                (check.status === "warning" || check.status === "blocked") && !check.dismissed,
        )
        .sort((left, right) => rank(left) - rank(right) || right.rows - left.rows);
}

export function toLookAt(checks: CheckInfo[]): Finding[] {
    return openFindings(checks).filter((check) => check.status === "warning" && !check.handled);
}

function plural(amount: number, one: string, many: string): string {
    return `${count(amount)} ${amount === 1 ? one : many}`;
}

export function ProblemCounts({ checks }: { checks: CheckInfo[] | null | undefined }) {
    const open = openFindings(checks ?? []);
    const blocking = open.filter((check) => check.status === "blocked").length;
    const warnings = toLookAt(checks ?? []).length;
    if (blocking === 0 && warnings === 0) {
        return null;
    }
    const said = [
        blocking > 0 && plural(blocking, "check stops training", "checks stop training"),
        warnings > 0 && plural(warnings, "warning", "warnings"),
    ].filter(Boolean);
    return (
        <span className="inline-flex items-center gap-1 tabular-nums">
            <span className="sr-only">{said.join(", ")}</span>
            {blocking > 0 && (
                <span
                    aria-hidden="true"
                    className="inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-destructive/12 px-1.5 text-sm leading-none font-semibold text-destructive"
                >
                    {count(blocking)}
                </span>
            )}
            {warnings > 0 && (
                <span
                    aria-hidden="true"
                    className="inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-warning/14 px-1.5 text-sm leading-none font-semibold text-warning"
                >
                    {count(warnings)}
                </span>
            )}
        </span>
    );
}

function toneOf(check: Finding): Tone {
    if (check.status === "blocked") {
        return "destructive";
    }
    if (check.status === "warning") {
        return check.handled ? "info" : "warning";
    }
    return check.status === "ok" ? "success" : "neutral";
}

function blockedText(check: CheckInfo): string {
    if (check.check === "single_label") {
        return "Can't train: only one label";
    }
    return check.count > 0
        ? "Can't train: too few rows"
        : "Can't train: no rows with an input and an answer";
}

export function verdictOf(checks: CheckInfo[]): { tone: Tone; text: string } {
    const blocked = checks.find((check) => check.status === "blocked");
    if (blocked) {
        return { tone: "destructive", text: blockedText(blocked) };
    }
    const open = toLookAt(checks).length;
    return open > 0
        ? { tone: "warning", text: `${open} ${open === 1 ? "needs" : "need"} attention` }
        : { tone: "success", text: "Ready to train" };
}

const TONE_ICON: Record<Tone, typeof IconCircleCheck> = {
    success: IconCircleCheck,
    info: IconInfoCircle,
    warning: IconAlertTriangle,
    destructive: IconAlertCircle,
    neutral: IconInfoCircle,
};

const TONE_TEXT: Record<Tone, string> = {
    success: "text-success",
    info: "text-info",
    warning: "text-warning",
    destructive: "text-destructive",
    neutral: "text-muted-foreground",
};

const TONE_FILL: Record<Tone, string> = {
    success: "bg-success",
    info: "bg-info",
    warning: "bg-warning",
    destructive: "bg-destructive",
    neutral: "bg-muted-foreground",
};

function Verdict({ checks, shape }: { checks: CheckInfo[]; shape: QueryShape }) {
    const verdict = verdictOf(checks);
    const Icon = TONE_ICON[verdict.tone];
    const sampled =
        shape.checked !== null && shape.checked !== undefined && shape.checked < shape.rows;
    return (
        <div className="flex items-start gap-3 border-b px-4 py-3.5">
            <Icon
                aria-hidden="true"
                className={cn("mt-0.5 size-5 shrink-0", TONE_TEXT[verdict.tone])}
            />
            <div className="flex min-w-0 flex-col gap-0.5">
                <p className={cn("font-semibold", TONE_TEXT[verdict.tone])}>{verdict.text}</p>
                <p className="text-sm text-muted-foreground tabular-nums">
                    {sampled
                        ? `Checked a random ${count(shape.checked ?? 0)} of ${rowsText(shape.rows)}; label balance counts every row.`
                        : `Checked all ${rowsText(shape.rows)}.`}
                </p>
            </div>
        </div>
    );
}

function Facts({ shape }: { shape: QueryShape }) {
    const quality = shape.quality;
    if (!quality) {
        return null;
    }
    const facts: [string, string][] = [
        ["Rows", count(shape.rows)],
        ["Labels", count(quality.labels)],
        ["Largest label", shape.largest_share === null ? "–" : percent(shape.largest_share)],
        ["Empty", count(quality.empty)],
        ["Repeated", count(quality.duplicates)],
    ];
    return (
        <dl className="grid grid-cols-3 border-b @lg/quality:grid-cols-5">
            {facts.map(([label, value]) => (
                <div key={label} className="flex min-w-0 flex-col gap-0.5 px-4 py-3">
                    <dt className="truncate text-sm text-muted-foreground">{label}</dt>
                    <dd className="text-lg font-semibold tabular-nums">{value}</dd>
                </div>
            ))}
        </dl>
    );
}

function Share({ share, tone }: { share: number; tone: Tone }) {
    return (
        <span
            role="img"
            aria-label={`${percent(share)} of rows`}
            className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-secondary"
        >
            <span
                className={cn("block h-full rounded-full", TONE_FILL[tone])}
                style={{ width: `${Math.max(4, Math.min(100, share * 100))}%` }}
            />
        </span>
    );
}

function Threshold({ check, limits }: { check: Finding; limits: Limits | null }) {
    const person = usePerson();
    if (!limits) {
        return null;
    }
    const text =
        check.check === "balance"
            ? `Rare = fewer than ${count(limits.minLabelRows)} rows · too large = over ${percent(limits.majorityShare)} of rows`
            : check.check === "length" && check.columns.length > 0
              ? `Long = over ${count(limits.longTokens)} tokens, about ${limits.charsPerToken} characters a token`
              : null;
    if (!text) {
        return null;
    }
    return (
        <p className="text-sm text-muted-foreground tabular-nums">
            {text}
            {allows(person?.role, "admin") && check.check === "balance" && (
                <>
                    {" · "}
                    <Link
                        href="/settings/data"
                        className="whitespace-nowrap text-primary hover:underline"
                    >
                        Settings › Data
                    </Link>
                </>
            )}
        </p>
    );
}

function Examples({ check }: { check: Finding }) {
    if (check.columns.length === 0 || check.table.length === 0) {
        return null;
    }
    const last = check.columns.length - 1;
    return (
        <div className="overflow-hidden rounded-md border">
            <Table className="table-fixed">
                <TableHeader>
                    <TableRow className="hover:bg-transparent">
                        {check.columns.map((column, index) => (
                            <TableHead
                                key={column}
                                className={
                                    index === 0
                                        ? undefined
                                        : index === last
                                          ? "w-40 text-right"
                                          : "w-40"
                                }
                            >
                                {column}
                            </TableHead>
                        ))}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {keyedByText(check.table, (cells) => cells.join("\u0000")).map(
                        ({ key, item: cells }) => (
                            <TableRow key={key} className="last:border-b-0">
                                {cells.map((cell, index) => (
                                    <TableCell
                                        key={check.columns[index] ?? index}
                                        className={
                                            index === last && index > 0
                                                ? "text-right text-muted-foreground"
                                                : "max-w-0 truncate"
                                        }
                                        title={cell}
                                    >
                                        {cell}
                                    </TableCell>
                                ))}
                            </TableRow>
                        ),
                    )}
                </TableBody>
            </Table>
        </div>
    );
}

export type FixContext = {
    limits: Limits | null;
    perLabel: number;
    rare: boolean;
};

function fixesFor(check: Finding, context: FixContext, perLabel: number): Fix[] {
    const { limits } = context;
    switch (check.check) {
        case "conflicts":
            return [
                {
                    label: "Keep the most common label",
                    done: "Kept the most common label of each input",
                    cleanup: { conflicts: "common" },
                    step: conflictsStep("common"),
                },
                {
                    label: "Drop those inputs",
                    done: "Dropped inputs with more than one label",
                    cleanup: { conflicts: "drop" },
                    step: conflictsStep("drop"),
                },
            ];
        case "balance": {
            const found: Fix[] = [];
            if (context.rare && limits) {
                found.push({
                    label: `Drop labels under ${rowsText(limits.minLabelRows)}`,
                    done: `Dropped labels under ${rowsText(limits.minLabelRows)}`,
                    cleanup: { rare: limits.minLabelRows },
                    step: rareStep(limits.minLabelRows),
                });
            }
            found.push({
                label: `Keep at most ${count(perLabel)} a label`,
                done: `Kept at most ${rowsText(perLabel)} a label`,
                cleanup: { per_label: perLabel },
                step: perLabelStep(perLabel),
            });
            return found;
        }
        case "length":
            return limits && check.columns.length > 0
                ? [
                      {
                          label: `Drop inputs over ${count(limits.longTokens)} tokens`,
                          done: `Dropped inputs over ${count(limits.longTokens)} tokens`,
                          cleanup: { max_tokens: limits.longTokens },
                          step: longStep(limits.longTokens, limits.charsPerToken),
                      },
                  ]
                : [];
        case "personal_data":
            return [
                {
                    label: "Mask them",
                    done: "Masked emails, phone numbers, card numbers and IBANs",
                    cleanup: { personal_data: "mask" },
                    step: personalStep("mask"),
                },
                {
                    label: "Drop those rows",
                    done: "Dropped rows with personal data",
                    cleanup: { personal_data: "drop" },
                    step: personalStep("drop"),
                },
            ];
        default:
            return [];
    }
}

function FindingCard({
    check,
    total,
    context,
    actionable,
    fixReady,
    dismiss,
    onShowRows,
    onFix,
}: {
    check: Finding;
    total: number;
    context: FixContext;
    actionable: boolean;
    fixReady: boolean;
    dismiss: ReturnType<typeof useDismiss> | null;
    onShowRows: (check: Finding) => void;
    onFix: (fix: Fix) => void;
}) {
    const [perLabel, setPerLabel] = useState(context.perLabel);
    const fixes = actionable ? fixesFor(check, context, perLabel) : [];
    const showable = actionable && SHOWN.has(check.check) && check.rows > 0;
    const tone = toneOf(check);
    const share = check.rows / Math.max(total, 1);
    return (
        <li className="flex flex-col rounded-lg border bg-card">
            <div className="flex min-h-12 items-start gap-3 px-4 py-2.5">
                <StatusDot tone={tone} className="mt-1" />
                <span className="flex min-w-0 flex-1 flex-col gap-1">
                    <span className="font-medium">{check.title}</span>
                    {check.rows > 0 && (
                        <span className="flex items-center gap-2 text-sm text-muted-foreground tabular-nums">
                            <Share share={share} tone={tone} />
                            {`${rowsText(check.rows)} · ${percent(share)}`}
                        </span>
                    )}
                </span>
                {(showable || (dismiss && check.status === "warning" && !check.handled)) && (
                    <span className="flex shrink-0 items-center gap-1">
                        {showable && (
                            <Button variant="ghost" size="sm" onClick={() => onShowRows(check)}>
                                <IconEye />
                                Show rows
                            </Button>
                        )}
                        {dismiss && check.status === "warning" && !check.handled && (
                            <Tooltip>
                                <TooltipTrigger asChild>
                                    <Button
                                        variant="ghost"
                                        size="icon-sm"
                                        aria-label={`Dismiss ${check.title} for this dataset`}
                                        disabled={dismiss.dismiss.isPending}
                                        loading={dismiss.dismissing(check)}
                                        onClick={() => dismiss.dismiss.mutate(check)}
                                    >
                                        <IconX />
                                    </Button>
                                </TooltipTrigger>
                                <TooltipContent>Dismiss for this dataset</TooltipContent>
                            </Tooltip>
                        )}
                    </span>
                )}
            </div>
            <div className="flex flex-col gap-3 border-t px-4 py-3">
                <p className="text-muted-foreground">
                    {check.handled ? `${check.detail} Nothing to fix.` : check.detail}
                </p>
                <Threshold check={check} limits={context.limits} />
                {hasPersonalReport(check) ? (
                    <PersonalDataReport check={check} />
                ) : (
                    <Examples check={check} />
                )}
            </div>
            {fixes.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 border-t bg-background px-4 py-2.5">
                    <span className="mr-1 text-sm text-muted-foreground">Fix</span>
                    {fixes.map((fix) => (
                        <span key={fix.label} className="inline-flex items-center gap-2">
                            {fix.cleanup.per_label !== undefined && (
                                <NumberField
                                    aria-label="Rows a label"
                                    value={perLabel}
                                    min={1}
                                    max={50_000_000}
                                    format={{ maximumFractionDigits: 0 }}
                                    onValueChange={(value) => value !== null && setPerLabel(value)}
                                    className="w-32"
                                    groupClassName="w-full"
                                />
                            )}
                            <Button
                                variant="outline"
                                size="sm"
                                disabled={!fixReady}
                                onClick={() => onFix(fix)}
                            >
                                {fix.label}
                            </Button>
                        </span>
                    ))}
                </div>
            )}
        </li>
    );
}

function Effect({ effect }: { effect: FixEffect }) {
    const change = effect.after === null ? null : effect.after - effect.before;
    return (
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b bg-background px-4 py-2.5 text-sm tabular-nums">
            <IconCircleCheck aria-hidden="true" className="size-4 shrink-0 text-success" />
            <span className="text-success">{effect.done}</span>
            <span className="text-muted-foreground">
                {change === null
                    ? "Running…"
                    : change === 0
                      ? "No rows dropped"
                      : `${change < 0 ? "−" : "+"}${rowsText(Math.abs(change))} · ${count(effect.before)} → ${count(effect.after)}`}
            </span>
        </div>
    );
}

function checkResult(check: CheckInfo, total: number): string {
    const rows = check.rows ?? 0;
    if (check.dismissed) {
        return "Dismissed for this dataset";
    }
    if ((check.status === "warning" || check.status === "blocked") && rows > 0) {
        return `${rowsText(rows)} · ${percent(rows / Math.max(total, 1))}`;
    }
    return check.detail;
}

function checkTone(check: CheckInfo): Tone {
    if (check.dismissed || check.status === "skipped" || check.status === "off") {
        return "neutral";
    }
    return toneOf(findingOf(check));
}

const CHECK_ABOUT: Record<string, string> = {
    empty: "Counts the rows that have both an input and an answer.",
    single_label: "A model needs at least two labels to learn a choice.",
    duplicates: "Finds inputs that appear more than once.",
    conflicts: "Finds the same input with different answers.",
    balance: "Flags a label over 90% of rows, or one under 10 rows.",
    leakage: "Finds test inputs that also appear in training.",
    length: "Flags empty inputs and ones too long for the model.",
    personal_data: "Looks for emails, phone and card numbers, IBANs and addresses.",
    near_duplicates: "Finds inputs 90% alike or more to an earlier one.",
};

function AllChecks({
    checks,
    total,
    dismiss,
}: {
    checks: CheckInfo[];
    total: number;
    dismiss: ReturnType<typeof useDismiss> | null;
}) {
    const ordered = [...checks].sort(
        (left, right) =>
            Number(left.dismissed) - Number(right.dismissed) ||
            RANK[left.status] - RANK[right.status],
    );
    return (
        <ul className="flex flex-col divide-y rounded-lg border bg-card">
            {ordered.map((check) => (
                <li key={check.check} className="flex items-start gap-3 px-4 py-2.5">
                    <StatusDot tone={checkTone(check)} />
                    <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                        <span className="flex min-w-0 items-baseline gap-3">
                            <span className="shrink-0 font-medium">{check.title}</span>
                            <span
                                className="min-w-0 flex-1 truncate text-right text-sm text-muted-foreground tabular-nums"
                                title={checkResult(check, total)}
                            >
                                {checkResult(check, total)}
                            </span>
                        </span>
                        {CHECK_ABOUT[check.check] && (
                            <span className="text-sm text-muted-foreground">
                                {CHECK_ABOUT[check.check]}
                            </span>
                        )}
                    </span>
                    {check.dismissed && dismiss && (
                        <Button
                            variant="link"
                            size="sm"
                            className="h-auto shrink-0 p-0 text-sm"
                            disabled={dismiss.restore.isPending}
                            loading={dismiss.restoring(check)}
                            onClick={() => dismiss.restore.mutate(check)}
                        >
                            Show again
                        </Button>
                    )}
                </li>
            ))}
        </ul>
    );
}

type QualityState = {
    shape: QueryShape | undefined;
    counting: boolean;
    dataset: string | null;
};

function NotChecked({ counting, className }: { counting: boolean; className?: string }) {
    return (
        <p className={cn("px-4 py-3 text-muted-foreground", className)}>
            {counting
                ? "Checking rows…"
                : "Run a query that returns input and label to check its rows."}
        </p>
    );
}

function DismissError({ dismissing }: { dismissing: ReturnType<typeof useDismiss> }) {
    return (
        <div className="px-4 pb-4 empty:hidden">
            <ErrorLine error={dismissing.dismiss.error ?? dismissing.restore.error} />
        </div>
    );
}

export function QualityOverview({
    shape,
    counting,
    dataset,
    actionable,
    fixReady,
    context,
    effect,
    onShowRows,
    onFix,
    stale = false,
    children,
}: QualityState & {
    stale?: boolean;
    children?: ReactNode;
    actionable: boolean;
    fixReady: boolean;
    context: FixContext;
    effect: FixEffect | null;
    onShowRows: (check: Finding) => void;
    onFix: (fix: Fix) => void;
}) {
    const dismissing = useDismiss(dataset ?? "");
    const dismiss = dataset ? dismissing : null;
    if (!shape?.quality || !shape.checks) {
        return (
            <>
                {counting && <NotChecked counting className="border-b" />}
                {children}
            </>
        );
    }
    const open = openFindings(shape.checks);
    const total = shape.checked ?? shape.rows;
    return (
        <div className="@container/quality flex flex-col">
            {stale && (
                <p className="mx-4 mt-3 rounded-md border border-dashed px-3 py-1.5 text-sm text-muted-foreground">
                    From the last run that worked
                </p>
            )}
            <div className={cn("flex flex-col", stale && "opacity-60")}>
                {effect && <Effect effect={effect} />}
                <Verdict checks={shape.checks} shape={shape} />
                <Facts shape={shape} />
            </div>
            {children}
            {open.length > 0 && (
                <section
                    aria-label="Needs attention"
                    className={cn("flex flex-col gap-2 p-4", stale && "opacity-60")}
                >
                    <h3 className="text-sm font-medium">Needs attention</h3>
                    <ul className="flex flex-col gap-3">
                        {open.map((check) => (
                            <FindingCard
                                key={check.check}
                                check={check}
                                total={total}
                                context={context}
                                actionable={actionable}
                                fixReady={fixReady}
                                dismiss={dismiss}
                                onShowRows={onShowRows}
                                onFix={onFix}
                            />
                        ))}
                    </ul>
                </section>
            )}
            <DismissError dismissing={dismissing} />
        </div>
    );
}

export function QualityChecks({ shape, counting, dataset }: QualityState) {
    const dismissing = useDismiss(dataset ?? "");
    const dismiss = dataset ? dismissing : null;
    if (!shape?.quality || !shape.checks) {
        return <NotChecked counting={counting} />;
    }
    return (
        <div className="flex flex-col">
            <section aria-label="All checks" className="flex flex-col gap-2 px-4 pt-4 pb-4">
                <div className="flex items-center gap-1.5">
                    <h3 className="text-sm font-medium">All checks</h3>
                    <InfoTip label="About all checks">
                        Train and test overlap and near duplicates are checked when the version is
                        saved, after its built-in steps.
                    </InfoTip>
                </div>
                <AllChecks
                    checks={shape.checks}
                    total={shape.checked ?? shape.rows}
                    dismiss={dismiss}
                />
            </section>
            <DismissError dismissing={dismissing} />
        </div>
    );
}
