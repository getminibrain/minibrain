import { Badge, Button, Switch } from "obp-ui";
import { useState } from "react";
import type { ExampleAnswer } from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { type DiffPart, differs, wordDiff } from "~/lib/wordDiff";
import { type DiffSide, DiffText } from "~/pages/feedback/AnswerDiff";
import { ANSWERS_PAGE, AnswersLoading, SideScores, type ViewProps } from "./parts";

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

export function RewriteResults({ slug, version }: ViewProps) {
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
