import { Badge, Button } from "obp-ui";
import { useState } from "react";
import type { AnswerSide, ExampleAnswer } from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { placeOf } from "~/lib/citations";
import { ANSWERS_PAGE, AnswerColumn, AnswersLoading, Conversation, type ViewProps } from "./parts";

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

export function AnswerResults({ slug, version }: ViewProps) {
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
