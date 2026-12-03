import { Badge, Button, Switch } from "obp-ui";
import { useState } from "react";
import type { ExampleAnswer, VersionInfo } from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { ANSWERS_PAGE, AnswerColumn, AnswersLoading, Conversation } from "./parts";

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

export function FreeTextResults({ slug, version }: { slug: string; version: VersionInfo }) {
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
