import { Badge, Button, Switch } from "obp-ui";
import { type ReactNode, useState } from "react";
import type { AnswerSide, ExampleAnswer, QueryRunInfo } from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { ANSWERS_PAGE, AnswersLoading, SideScores, type ViewProps } from "./parts";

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

export function SqlResults({ slug, version }: ViewProps) {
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
