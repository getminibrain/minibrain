import {
    Button,
    Switch,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "obp-ui";
import { useState } from "react";
import type { ExampleAnswer, FieldAnswer } from "~/api/client";
import { useVersionAnswers } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { percent } from "~/lib/format";
import { ANSWERS_PAGE, AnswersLoading, type Split, type ViewProps } from "./parts";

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

export function ExtractResults({ slug, version }: ViewProps) {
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
