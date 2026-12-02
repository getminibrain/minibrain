import {
    Badge,
    Button,
    Switch,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "obp-ui";
import { type ComponentType, type ReactNode, useState } from "react";
import type {
    AnswerSide,
    ExampleAnswer,
    FieldAnswer,
    QueryRunInfo,
    VersionInfo,
} from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { placeOf } from "~/lib/citations";
import { percent } from "~/lib/format";
import { checkSentence } from "~/lib/judging";
import { metricName } from "~/lib/metrics";
import { type DiffPart, differs, wordDiff } from "~/lib/wordDiff";
import { type DiffSide, DiffText } from "~/pages/feedback/AnswerDiff";

type Split = NonNullable<VersionInfo["held_out"]>;
type Decision = NonNullable<VersionInfo["promotion"]>;

const MATRIX_LABELS = 10;
const NOT_A_LABEL = "Not a label";
const ANSWERS_PAGE = 10;
const ROLE_NAMES: Record<string, string> = { user: "User", assistant: "Assistant" };

export function GraderScores({ split, main }: { split: Split; main: string | null | undefined }) {
    const others = split.scores.filter((item) => item.metric !== main);
    if (others.length === 0) {
        return null;
    }
    return (
        <div className="flex flex-wrap gap-x-8 gap-y-2">
            {others.map((item) => (
                <div key={`${item.grader}:${item.metric}`} className="min-w-24">
                    <div className="text-sm text-muted-foreground">{metricName(item.metric)}</div>
                    <div className="text-base font-semibold tabular-nums">
                        {item.metric === "macro_f1" ? item.value.toFixed(3) : percent(item.value)}
                    </div>
                </div>
            ))}
        </div>
    );
}

export function ScoredBy({ version }: { version: VersionInfo }) {
    const graders = [
        ...new Set(
            (version.held_out?.scores ?? []).map(
                (item) => `${metricName(item.grader).toLowerCase()} v${item.version}`,
            ),
        ),
    ];
    if (graders.length === 0) {
        return null;
    }
    return <p className="text-sm text-muted-foreground">{`Scored by ${graders.join(", ")}`}</p>;
}

export function PromotionDecision({ decision }: { decision: Decision }) {
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold">Can it go live?</h3>
                <Badge variant={decision.passed ? "success" : "warning"}>
                    {decision.passed ? "Yes" : "Not yet"}
                </Badge>
            </div>
            {decision.checks.length === 0 ? (
                <p className="text-muted-foreground">
                    The deploy rule asks for nothing, so any ready version can go live.
                </p>
            ) : (
                <ul className="flex flex-col gap-1">
                    {decision.checks.map((check) => (
                        <li key={check.name} className="flex flex-wrap items-baseline gap-2">
                            <Badge variant={check.passed ? "success" : "destructive"}>
                                {check.passed ? "Met" : "Not met"}
                            </Badge>
                            <span>{checkSentence(check)}</span>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

function confusionCount(split: Split, gold: string, predicted: string | null): number {
    if (gold === predicted) {
        return split.labels?.find((item) => item.label === gold)?.correct ?? 0;
    }
    return (
        split.confusion?.find((item) => item.gold === gold && item.predicted === predicted)
            ?.count ?? 0
    );
}

function ConfusionMatrix({ split }: { split: Split }) {
    const labels = (split.labels ?? []).map((item) => item.label);
    const invalid = (split.confusion ?? []).some((item) => item.predicted === null);
    const columns: (string | null)[] = invalid ? [...labels, null] : labels;
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Expected</TableHead>
                        {columns.map((label) => (
                            <TableHead key={label ?? NOT_A_LABEL} className="text-right">
                                {label ?? NOT_A_LABEL}
                            </TableHead>
                        ))}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {labels.map((gold) => (
                        <TableRow key={gold}>
                            <TableCell className="font-mono">{gold}</TableCell>
                            {columns.map((predicted) => {
                                const value = confusionCount(split, gold, predicted);
                                const right = gold === predicted;
                                return (
                                    <TableCell
                                        key={predicted ?? NOT_A_LABEL}
                                        className={`text-right ${value === 0 ? "text-faint" : right ? "text-success" : "text-destructive"}`}
                                    >
                                        {value}
                                    </TableCell>
                                );
                            })}
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}

function ConfusionList({ split }: { split: Split }) {
    const items = (split.confusion ?? []).slice(0, 20);
    if (items.length === 0) {
        return <p className="text-muted-foreground">No held-out row went to the wrong label.</p>;
    }
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Expected</TableHead>
                        <TableHead>Answered</TableHead>
                        <TableHead className="text-right">Rows</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {items.map((item) => (
                        <TableRow key={`${item.gold}→${item.predicted ?? ""}`}>
                            <TableCell className="font-mono">{item.gold}</TableCell>
                            <TableCell className="font-mono">
                                {item.predicted ?? NOT_A_LABEL}
                            </TableCell>
                            <TableCell className="text-right">{item.count}</TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}

function LabelCounts({ split }: { split: Split }) {
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Label</TableHead>
                        <TableHead className="text-right">Rows</TableHead>
                        <TableHead className="text-right">Answered</TableHead>
                        <TableHead className="text-right">Right</TableHead>
                        <TableHead className="text-right">Precision</TableHead>
                        <TableHead className="text-right">Recall</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {(split.labels ?? []).map((item) => (
                        <TableRow key={item.label}>
                            <TableCell className="font-mono">{item.label}</TableCell>
                            <TableCell className="text-right">{item.support}</TableCell>
                            <TableCell className="text-right">{item.predicted}</TableCell>
                            <TableCell className="text-right">{item.correct}</TableCell>
                            <TableCell className="text-right">{percent(item.precision)}</TableCell>
                            <TableCell className="text-right">{percent(item.recall)}</TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </div>
    );
}

function ClassifyResults({ version }: { version: VersionInfo }) {
    const split = version.held_out;
    if (!split || (split.labels ?? []).length === 0) {
        return null;
    }
    return (
        <div className="flex min-w-0 flex-col gap-4">
            <div className="flex min-w-0 flex-col gap-2">
                <div>
                    <h3 className="text-base font-semibold">Labels</h3>
                    <p className="text-sm text-muted-foreground">
                        Held-out rows per label and how many it got right.
                    </p>
                </div>
                <LabelCounts split={split} />
            </div>
            <div className="flex min-w-0 flex-col gap-2">
                <div>
                    <h3 className="text-base font-semibold">Confusion</h3>
                    <p className="text-sm text-muted-foreground">
                        Which label it answered for each expected one.
                    </p>
                </div>
                {(split.labels ?? []).length <= MATRIX_LABELS ? (
                    <ConfusionMatrix split={split} />
                ) : (
                    <ConfusionList split={split} />
                )}
            </div>
        </div>
    );
}

function SideScores({ side, main }: { side: AnswerSide; main: string | null | undefined }) {
    const ordered = Object.entries(side.scores).sort(([left], [right]) =>
        left === main ? -1 : right === main ? 1 : left.localeCompare(right),
    );
    return (
        <p className="flex flex-wrap gap-x-3 text-sm text-muted-foreground tabular-nums">
            {ordered.map(([metric, value]) => (
                <span key={metric} className={metric === main ? "text-foreground" : undefined}>
                    {`${metricName(metric)} ${percent(value)}`}
                </span>
            ))}
        </p>
    );
}

function AnswerColumn({
    title,
    side,
    text,
    main,
}: {
    title: string;
    side?: AnswerSide | null;
    text?: string;
    main?: string | null;
}) {
    return (
        <div className="flex min-w-0 flex-col gap-1">
            <span className="font-medium">{title}</span>
            {side && <SideScores side={side} main={main} />}
            <p className="whitespace-pre-wrap break-words text-base">
                {side ? side.answer || "(empty)" : (text ?? "–")}
            </p>
            {side?.reason && (
                <p className="text-sm text-muted-foreground">{`Judge: ${side.reason}`}</p>
            )}
        </div>
    );
}

function Conversation({ example }: { example: ExampleAnswer }) {
    return (
        <div className="flex flex-col gap-1">
            {example.messages.map((turn, index) => (
                <p
                    key={`${index}:${turn.role}`}
                    className="whitespace-pre-wrap break-words text-base"
                >
                    <span className="font-medium">{`${ROLE_NAMES[turn.role] ?? turn.role}: `}</span>
                    {turn.content}
                </p>
            ))}
        </div>
    );
}

function AnswersLoading() {
    return (
        <SkeletonRows
            label="Loading answers"
            rows={4}
            lines={3}
            className="rounded-md border px-4"
            rowClassName="py-4"
        />
    );
}

function AnswerRow({
    example,
    number,
    live,
    main,
}: {
    example: ExampleAnswer;
    number: number;
    live: number | null | undefined;
    main: string | null | undefined;
}) {
    return (
        <li className="flex flex-col gap-3 py-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <Conversation example={example} />
                {example.worse && <Badge variant="warning">Worse than live</Badge>}
            </div>
            <div className="grid gap-4 md:grid-cols-3">
                <AnswerColumn title="Expected" text={example.expected} />
                <AnswerColumn title={`v${number}`} side={example.version} main={main} />
                <AnswerColumn
                    title={live === null || live === undefined ? "Live" : `Live, v${live}`}
                    side={example.live}
                    text={
                        live === null || live === undefined
                            ? "No version is live."
                            : "Not answered on this row."
                    }
                    main={main}
                />
            </div>
        </li>
    );
}

function FreeTextResults({ slug, version }: { slug: string; version: VersionInfo }) {
    const can = useCan();
    const scored = version.status === "ready" && Boolean(version.held_out);
    const answers = useVersionAnswers(slug, version.number, can.build && scored);
    const [worseOnly, setWorseOnly] = useState(false);
    const [shown, setShown] = useState(ANSWERS_PAGE);
    if (!scored) {
        return null;
    }
    if (!can.build) {
        return <p className="text-muted-foreground">Reading the answers needs the Builder role.</p>;
    }
    const found = answers.data;
    const worse = (found?.examples ?? []).filter((example) => example.worse);
    const rows = worseOnly ? worse : (found?.examples ?? []);
    return (
        <div data-wide className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <h3 className="text-base font-semibold">Answers</h3>
                    <p className="text-sm text-muted-foreground">
                        {found?.live === null || found?.live === undefined
                            ? "Each held-out conversation with the expected answer and this version's, with its scores and the judge's reason."
                            : `Each held-out conversation with the expected answer, this version's and the live v${found.live}'s, with their scores and the judge's reasons.`}
                    </p>
                </div>
                <label htmlFor="worse-only" className="flex items-center gap-2">
                    <Switch
                        id="worse-only"
                        checked={worseOnly}
                        disabled={found?.live === null || found?.live === undefined}
                        onCheckedChange={(checked) => {
                            setWorseOnly(checked);
                            setShown(ANSWERS_PAGE);
                        }}
                    />
                    <span className="tabular-nums">{`Worse than live (${worse.length})`}</span>
                </label>
            </div>
            {answers.data ? (
                <ErrorLine error={answers.error} onRetry={answers.refetch} />
            ) : (
                <SectionError error={answers.error} retry={answers.refetch} />
            )}
            {answers.isLoading && <AnswersLoading />}
            {found && rows.length === 0 && (
                <p className="text-muted-foreground">
                    {worseOnly
                        ? "No answer scores below the live version's."
                        : "No answers were kept for this version."}
                </p>
            )}
            {rows.length > 0 && (
                <ul className="flex flex-col divide-y rounded-md border px-4">
                    {rows.slice(0, shown).map((example, index) => (
                        <AnswerRow
                            key={`${index}:${example.expected}`}
                            example={example}
                            number={version.number}
                            live={found?.live}
                            main={found?.metric}
                        />
                    ))}
                </ul>
            )}
            {rows.length > shown && (
                <Button
                    variant="outline"
                    className="self-start"
                    onClick={() => setShown(shown + ANSWERS_PAGE)}
                >
                    {`Show ${Math.min(ANSWERS_PAGE, rows.length - shown)} more of ${rows.length - shown}`}
                </Button>
            )}
        </div>
    );
}

function FieldScores({ split }: { split: Split }) {
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Field</TableHead>
                        <TableHead className="text-right">Right</TableHead>
                        <TableHead className="text-right">Rows wrong</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {(split.fields ?? []).map((item) => {
                        const wrong = Math.round((1 - item.accuracy) * split.examples);
                        return (
                            <TableRow key={item.field}>
                                <TableCell className="font-mono">{item.field}</TableCell>
                                <TableCell className="text-right">
                                    {percent(item.accuracy)}
                                </TableCell>
                                <TableCell
                                    className={`text-right ${wrong > 0 ? "text-destructive" : "text-faint"}`}
                                >
                                    {wrong}
                                </TableCell>
                            </TableRow>
                        );
                    })}
                </TableBody>
            </Table>
        </div>
    );
}

function FieldValue({ value, wrong }: { value: string | null | undefined; wrong?: boolean }) {
    return (
        <span
            className={`break-words whitespace-pre-wrap ${wrong ? "text-destructive" : value === null || value === undefined ? "text-faint" : ""}`}
        >
            {value ?? "–"}
        </span>
    );
}

function FieldRows({
    example,
    number,
    live,
    every,
}: {
    example: ExampleAnswer;
    number: number;
    live: number | null | undefined;
    every: boolean;
}) {
    const fields = example.version.fields ?? [];
    const theirs = new Map((example.live?.fields ?? []).map((item) => [item.field, item]));
    const shown = every ? fields : fields.filter((item) => !item.right);
    const compared = live !== null && live !== undefined && example.live;
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Field</TableHead>
                        <TableHead>Expected</TableHead>
                        <TableHead>{`v${number}`}</TableHead>
                        {compared && <TableHead>{`Live, v${live}`}</TableHead>}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {shown.map((item: FieldAnswer) => {
                        const other = theirs.get(item.field);
                        return (
                            <TableRow key={item.field}>
                                <TableCell className="font-mono">{item.field}</TableCell>
                                <TableCell>
                                    <FieldValue value={item.expected} />
                                </TableCell>
                                <TableCell>
                                    <FieldValue value={item.answer} wrong={!item.right} />
                                </TableCell>
                                {compared && (
                                    <TableCell>
                                        <FieldValue
                                            value={other?.answer}
                                            wrong={other ? !other.right : false}
                                        />
                                    </TableCell>
                                )}
                            </TableRow>
                        );
                    })}
                </TableBody>
            </Table>
        </div>
    );
}

function WrongFields({ slug, version }: ViewProps) {
    const can = useCan();
    const scored = version.status === "ready" && Boolean(version.held_out);
    const answers = useVersionAnswers(slug, version.number, can.build && scored);
    const [every, setEvery] = useState(false);
    const [shown, setShown] = useState(ANSWERS_PAGE);
    if (!scored) {
        return null;
    }
    if (!can.build) {
        return <p className="text-muted-foreground">Reading the answers needs the Builder role.</p>;
    }
    const found = answers.data;
    const rows = (found?.examples ?? []).filter((example) =>
        (example.version.fields ?? []).some((item) => !item.right),
    );
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <h3 className="text-base font-semibold">Wrong fields</h3>
                    <p className="text-sm text-muted-foreground tabular-nums">
                        {found
                            ? `${rows.length} of ${found.examples.length} held-out rows ${rows.length === 1 ? "has" : "have"} a field wrong. Each shows the expected value beside this version's.`
                            : "Held-out rows with a field wrong, the expected value beside this version's."}
                    </p>
                </div>
                <label htmlFor="every-field" className="flex items-center gap-2">
                    <Switch id="every-field" checked={every} onCheckedChange={setEvery} />
                    Every field
                </label>
            </div>
            {answers.data ? (
                <ErrorLine error={answers.error} onRetry={answers.refetch} />
            ) : (
                <SectionError error={answers.error} retry={answers.refetch} />
            )}
            {answers.isLoading && <AnswersLoading />}
            {found && rows.length === 0 && (
                <p className="text-muted-foreground">Every held-out row has every field right.</p>
            )}
            {rows.length > 0 && (
                <ul className="flex flex-col divide-y rounded-md border px-4">
                    {rows.slice(0, shown).map((example, index) => (
                        <li
                            key={`${index}:${example.expected}`}
                            className="flex flex-col gap-2 py-4"
                        >
                            <p className="line-clamp-4 whitespace-pre-wrap break-words">
                                {example.messages.at(-1)?.content ?? ""}
                            </p>
                            <FieldRows
                                example={example}
                                number={version.number}
                                live={found?.live}
                                every={every}
                            />
                        </li>
                    ))}
                </ul>
            )}
            {rows.length > shown && (
                <Button
                    variant="outline"
                    className="self-start"
                    onClick={() => setShown(shown + ANSWERS_PAGE)}
                >
                    {`Show ${Math.min(ANSWERS_PAGE, rows.length - shown)} more of ${rows.length - shown}`}
                </Button>
            )}
        </div>
    );
}

function ExtractResults({ slug, version }: ViewProps) {
    const split = version.held_out;
    if (!split || (split.fields ?? []).length === 0) {
        return null;
    }
    const allRight = split.fields_all_right;
    return (
        <div data-wide className="flex min-w-0 flex-col gap-4">
            <div className="flex min-w-0 flex-col gap-2">
                <div>
                    <h3 className="text-base font-semibold">Fields</h3>
                    <p className="text-sm text-muted-foreground tabular-nums">
                        {allRight === null || allRight === undefined
                            ? "Held-out rows with each field right."
                            : `Held-out rows with each field right. Every field is right on ${percent(allRight)} of them.`}
                    </p>
                </div>
                <FieldScores split={split} />
            </div>
            <WrongFields slug={slug} version={version} />
        </div>
    );
}

function Marked({ text, parts, side }: { text: string; parts: DiffPart[] | null; side: DiffSide }) {
    return (
        <p className="whitespace-pre-wrap break-words text-base">
            {parts ? <DiffText parts={parts} side={side} /> : text || "(empty)"}
        </p>
    );
}

function RewriteRow({
    example,
    number,
    live,
    main,
    marked,
}: {
    example: ExampleAnswer;
    number: number;
    live: number | null | undefined;
    main: string | null | undefined;
    marked: boolean;
}) {
    const mine = example.version;
    const found = marked ? wordDiff(mine.answer, example.expected) : null;
    const parts = found && differs(found) ? found : null;
    return (
        <li className="grid gap-4 py-4 md:grid-cols-3">
            <div className="flex min-w-0 flex-col gap-1">
                <span className="font-medium">Original</span>
                <p className="whitespace-pre-wrap break-words text-base">
                    {example.messages.at(-1)?.content ?? ""}
                </p>
            </div>
            <div className="flex min-w-0 flex-col gap-1">
                <span className="font-medium">Expected</span>
                <Marked text={example.expected} parts={parts} side="after" />
            </div>
            <div className="flex min-w-0 flex-col gap-1">
                <span className="flex flex-wrap items-center gap-2 font-medium">
                    {`v${number}`}
                    {example.worse && <Badge variant="warning">Worse than live</Badge>}
                </span>
                <SideScores side={mine} main={main} />
                <Marked text={mine.answer} parts={parts} side="before" />
                {mine.reason && (
                    <p className="text-sm text-muted-foreground">{`Judge: ${mine.reason}`}</p>
                )}
                {example.live &&
                    live !== null &&
                    live !== undefined &&
                    example.live.answer !== mine.answer && (
                        <div className="mt-2 flex flex-col gap-1 border-t pt-2">
                            <span className="text-sm text-muted-foreground">{`Live, v${live}`}</span>
                            <SideScores side={example.live} main={main} />
                            <p className="whitespace-pre-wrap break-words text-muted-foreground">
                                {example.live.answer || "(empty)"}
                            </p>
                        </div>
                    )}
            </div>
        </li>
    );
}

function worstFirst(rows: ExampleAnswer[], metric: string | null): ExampleAnswer[] {
    const score = (row: ExampleAnswer) => (metric ? (row.version.scores[metric] ?? 1) : 1);
    return [...rows].sort((left, right) => score(left) - score(right));
}

function RewriteResults({ slug, version }: ViewProps) {
    const can = useCan();
    const scored = version.status === "ready" && Boolean(version.held_out);
    const answers = useVersionAnswers(slug, version.number, can.build && scored);
    const [marked, setMarked] = useState(true);
    const [worseOnly, setWorseOnly] = useState(false);
    const [shown, setShown] = useState(ANSWERS_PAGE);
    if (!scored) {
        return null;
    }
    if (!can.build) {
        return <p className="text-muted-foreground">Reading the answers needs the Builder role.</p>;
    }
    const found = answers.data;
    const noLive = found?.live === null || found?.live === undefined;
    const worse = (found?.examples ?? []).filter((example) => example.worse);
    const metric = found?.metric ?? null;
    const rows = worstFirst(worseOnly ? worse : (found?.examples ?? []), metric);
    return (
        <div data-wide className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <h3 className="text-base font-semibold">Rewrites</h3>
                    <p className="text-sm text-muted-foreground">
                        Each held-out original beside the expected rewrite and this version's,
                        lowest scores first, with the words they differ in marked.
                    </p>
                </div>
                <div className="flex flex-wrap items-center gap-4">
                    <label htmlFor="mark-differences" className="flex items-center gap-2">
                        <Switch
                            id="mark-differences"
                            checked={marked}
                            onCheckedChange={setMarked}
                        />
                        Mark differences
                    </label>
                    <label htmlFor="rewrites-worse" className="flex items-center gap-2">
                        <Switch
                            id="rewrites-worse"
                            checked={worseOnly}
                            disabled={noLive}
                            onCheckedChange={(checked) => {
                                setWorseOnly(checked);
                                setShown(ANSWERS_PAGE);
                            }}
                        />
                        <span className="tabular-nums">{`Worse than live (${worse.length})`}</span>
                    </label>
                </div>
            </div>
            {answers.data ? (
                <ErrorLine error={answers.error} onRetry={answers.refetch} />
            ) : (
                <SectionError error={answers.error} retry={answers.refetch} />
            )}
            {answers.isLoading && <AnswersLoading />}
            {found && rows.length === 0 && (
                <p className="text-muted-foreground">
                    {worseOnly
                        ? "No rewrite scores below the live version's."
                        : "No answers were kept for this version."}
                </p>
            )}
            {rows.length > 0 && (
                <ul className="flex flex-col divide-y rounded-md border px-4">
                    {rows.slice(0, shown).map((example, index) => (
                        <RewriteRow
                            key={`${index}:${example.expected}`}
                            example={example}
                            number={version.number}
                            live={found?.live}
                            main={found?.metric}
                            marked={marked}
                        />
                    ))}
                </ul>
            )}
            {rows.length > shown && (
                <Button
                    variant="outline"
                    className="self-start"
                    onClick={() => setShown(shown + ANSWERS_PAGE)}
                >
                    {`Show ${Math.min(ANSWERS_PAGE, rows.length - shown)} more of ${rows.length - shown}`}
                </Button>
            )}
        </div>
    );
}

type QueryState = "failed" | "differ" | "match" | "pending";

const QUERY_BADGES: Record<
    QueryState,
    { label: string; variant: "destructive" | "warning" | "success" | "outline" }
> = {
    failed: { label: "Failed to run", variant: "destructive" },
    differ: { label: "Rows differ", variant: "warning" },
    match: { label: "Rows match", variant: "success" },
    pending: { label: "Not run", variant: "outline" },
};

const QUERY_ORDER: QueryState[] = ["failed", "differ", "pending", "match"];

function queryState(side: AnswerSide): QueryState {
    if (!side.sql) {
        return "pending";
    }
    if (side.sql.answer.error) {
        return "failed";
    }
    return side.sql.matched ? "match" : "differ";
}

function rowCount(run: QueryRunInfo): string {
    if (run.error) {
        return "did not run";
    }
    const rows = `${run.rows.toLocaleString()}${run.truncated ? "+" : ""}`;
    return `${rows} ${run.rows === 1 && !run.truncated ? "row" : "rows"}`;
}

function QueryText({ sql }: { sql: string }) {
    return (
        <pre className="max-h-48 overflow-auto rounded-md border bg-muted px-3 py-2 font-mono text-sm whitespace-pre-wrap break-words">
            {sql.trim() || "(empty)"}
        </pre>
    );
}

function QueryColumn({
    title,
    sql,
    run,
    children,
}: {
    title: string;
    sql: string;
    run: QueryRunInfo | null | undefined;
    children?: ReactNode;
}) {
    return (
        <div className="flex min-w-0 flex-col gap-1">
            <span className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-medium">{title}</span>
                {run && (
                    <span className="text-sm text-muted-foreground tabular-nums">
                        {rowCount(run)}
                    </span>
                )}
            </span>
            <QueryText sql={sql} />
            {run?.error && <p className="text-sm break-words text-destructive">{run.error}</p>}
            {children}
        </div>
    );
}

function QueryRow({
    example,
    number,
    main,
}: {
    example: ExampleAnswer;
    number: number;
    main: string | null | undefined;
}) {
    const mine = example.version;
    const state = queryState(mine);
    const badge = QUERY_BADGES[state];
    return (
        <li className="flex flex-col gap-3 py-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <p className="min-w-0 whitespace-pre-wrap break-words">
                    {example.messages.at(-1)?.content ?? ""}
                </p>
                <span className="flex items-center gap-2">
                    {example.worse && <Badge variant="warning">Worse than live</Badge>}
                    <Badge variant={badge.variant}>{badge.label}</Badge>
                </span>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
                <QueryColumn title="Expected" sql={example.expected} run={mine.sql?.expected} />
                <QueryColumn title={`v${number}`} sql={mine.answer} run={mine.sql?.answer}>
                    <SideScores side={mine} main={main} />
                    {mine.sql?.note && (
                        <p className="text-sm text-muted-foreground">{mine.sql.note}</p>
                    )}
                </QueryColumn>
            </div>
        </li>
    );
}

function SqlResults({ slug, version }: ViewProps) {
    const can = useCan();
    const scored = version.status === "ready" && Boolean(version.held_out);
    const answers = useVersionAnswers(slug, version.number, can.build && scored);
    const [wrongOnly, setWrongOnly] = useState(true);
    const [shown, setShown] = useState(ANSWERS_PAGE);
    if (!scored) {
        return null;
    }
    if (!can.build) {
        return <p className="text-muted-foreground">Reading the answers needs the Builder role.</p>;
    }
    const found = answers.data;
    const all = [...(found?.examples ?? [])].sort(
        (left, right) =>
            QUERY_ORDER.indexOf(queryState(left.version)) -
            QUERY_ORDER.indexOf(queryState(right.version)),
    );
    const counts = Object.fromEntries(
        QUERY_ORDER.map((state) => [
            state,
            all.filter((row) => queryState(row.version) === state).length,
        ]),
    ) as Record<QueryState, number>;
    const rows = wrongOnly ? all.filter((row) => queryState(row.version) !== "match") : all;
    return (
        <div data-wide className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                    <h3 className="text-base font-semibold">Queries</h3>
                    <p className="text-sm text-muted-foreground tabular-nums">
                        {found
                            ? `${counts.match} of ${all.length} held-out questions return the expected rows; ${counts.differ} return other rows and ${counts.failed} failed to run. Each shows the expected query beside this version's, with their row counts.`
                            : "Each held-out question with the expected query beside this version's, whether their rows match, and the error when one failed."}
                    </p>
                </div>
                <label htmlFor="queries-wrong" className="flex items-center gap-2">
                    <Switch
                        id="queries-wrong"
                        checked={wrongOnly}
                        onCheckedChange={(checked) => {
                            setWrongOnly(checked);
                            setShown(ANSWERS_PAGE);
                        }}
                    />
                    <span className="tabular-nums">{`Not matching (${all.length - counts.match})`}</span>
                </label>
            </div>
            {answers.data ? (
                <ErrorLine error={answers.error} onRetry={answers.refetch} />
            ) : (
                <SectionError error={answers.error} retry={answers.refetch} />
            )}
            {answers.isLoading && <AnswersLoading />}
            {found && rows.length === 0 && (
                <p className="text-muted-foreground">
                    {wrongOnly
                        ? "Every held-out question returns the expected rows."
                        : "No answers were kept for this version."}
                </p>
            )}
            {rows.length > 0 && (
                <ul className="flex flex-col divide-y rounded-md border px-4">
                    {rows.slice(0, shown).map((example, index) => (
                        <QueryRow
                            key={`${index}:${example.expected}`}
                            example={example}
                            number={version.number}
                            main={found?.metric}
                        />
                    ))}
                </ul>
            )}
            {rows.length > shown && (
                <Button
                    variant="outline"
                    className="self-start"
                    onClick={() => setShown(shown + ANSWERS_PAGE)}
                >
                    {`Show ${Math.min(ANSWERS_PAGE, rows.length - shown)} more of ${rows.length - shown}`}
                </Button>
            )}
        </div>
    );
}

type ViewProps = { slug: string; version: VersionInfo };

type AnswerSourceInfo = NonNullable<AnswerSide["sources"]>[number];

function SourceItem({ source }: { source: AnswerSourceInfo }) {
    return (
        <li className="flex flex-col gap-1">
            <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{`[${source.number}] ${source.title}`}</span>
                {source.cited && (
                    <Badge variant={source.supports ? "success" : "warning"}>
                        {source.supports ? "Cited, supports" : "Cited, unsupported"}
                    </Badge>
                )}
                <span className="font-mono text-sm text-muted-foreground">
                    {placeOf(source.document, source.page)}
                </span>
            </span>
            <p className="line-clamp-4 whitespace-pre-wrap break-words text-sm text-muted-foreground">
                {source.text}
            </p>
        </li>
    );
}

function AnswerSourcesRow({
    example,
    number,
    live,
    main,
}: {
    example: ExampleAnswer;
    number: number;
    live: number | null | undefined;
    main: string | null | undefined;
}) {
    const sources = example.version.sources ?? [];
    const changed = example.live && example.live.answer !== example.version.answer;
    return (
        <li className="flex flex-col gap-3 py-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
                <Conversation example={example} />
                {example.worse && <Badge variant="warning">Worse than live</Badge>}
            </div>
            <div className="grid gap-6 lg:grid-cols-2">
                <div className="flex min-w-0 flex-col gap-2">
                    <span className="font-medium">{`Sources (${sources.length})`}</span>
                    {sources.length ? (
                        <ol className="flex flex-col gap-3">
                            {sources.map((source) => (
                                <SourceItem key={source.number} source={source} />
                            ))}
                        </ol>
                    ) : (
                        <p className="text-sm text-muted-foreground">
                            No source was given for this question.
                        </p>
                    )}
                </div>
                <div className="flex min-w-0 flex-col gap-4">
                    <AnswerColumn title={`v${number}`} side={example.version} main={main} />
                    <AnswerColumn title="Expected" text={example.expected} />
                    {changed && (
                        <AnswerColumn
                            title={live === null || live === undefined ? "Live" : `Live, v${live}`}
                            side={example.live}
                            main={main}
                        />
                    )}
                </div>
            </div>
        </li>
    );
}

function lowestFirst(rows: ExampleAnswer[], main: string | null | undefined): ExampleAnswer[] {
    const score = (example: ExampleAnswer) => (main ? (example.version.scores[main] ?? 1) : 1);
    return [...rows].sort((left, right) => score(left) - score(right));
}

function AnswerResults({ slug, version }: ViewProps) {
    const can = useCan();
    const scored = version.status === "ready" && Boolean(version.held_out);
    const answers = useVersionAnswers(slug, version.number, can.build && scored);
    const [shown, setShown] = useState(ANSWERS_PAGE);
    if (!scored) {
        return null;
    }
    if (!can.build) {
        return <p className="text-muted-foreground">Reading the answers needs the Builder role.</p>;
    }
    const found = answers.data;
    const rows = lowestFirst(found?.examples ?? [], found?.metric);
    return (
        <div data-wide className="flex min-w-0 flex-col gap-2">
            <div>
                <h3 className="text-base font-semibold">Answers and their sources</h3>
                <p className="text-sm text-muted-foreground">
                    Each held-out question with its sources, the chunks the index found or the
                    passages its row carried, this version's answer and the expected one, lowest
                    scores first. A cited source supports the answer when it holds the words of the
                    sentences citing it.
                </p>
            </div>
            {answers.data ? (
                <ErrorLine error={answers.error} onRetry={answers.refetch} />
            ) : (
                <SectionError error={answers.error} retry={answers.refetch} />
            )}
            {answers.isLoading && <AnswersLoading />}
            {found && rows.length === 0 && (
                <p className="text-muted-foreground">No answers were kept for this version.</p>
            )}
            {rows.length > 0 && (
                <ul className="flex flex-col divide-y rounded-md border px-4">
                    {rows.slice(0, shown).map((example, index) => (
                        <AnswerSourcesRow
                            key={`${index}:${example.expected}`}
                            example={example}
                            number={version.number}
                            live={found?.live}
                            main={found?.metric}
                        />
                    ))}
                </ul>
            )}
            {rows.length > shown && (
                <Button
                    variant="outline"
                    className="self-start"
                    onClick={() => setShown(shown + ANSWERS_PAGE)}
                >
                    {`Show ${Math.min(ANSWERS_PAGE, rows.length - shown)} more of ${rows.length - shown}`}
                </Button>
            )}
        </div>
    );
}

const VIEWS: Record<string, ComponentType<ViewProps>> = {
    classify: ClassifyResults,
    free_text: FreeTextResults,
    extract: ExtractResults,
    rewrite: RewriteResults,
    sql: SqlResults,
    answer: AnswerResults,
};

export const OWN_MISTAKES = new Set(["free_text", "extract", "rewrite", "sql", "answer"]);

export function PresetResults({ slug, version }: ViewProps) {
    const View = version.view ? VIEWS[version.view] : undefined;
    return View ? <View slug={slug} version={version} /> : null;
}
