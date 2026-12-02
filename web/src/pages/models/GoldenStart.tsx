import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { DropZone, Textarea } from "obp-ui";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { FormControl, FormRow } from "~/components/FormRows";
import { count } from "~/lib/format";
import { useDebounced } from "~/pages/data/SchemaChange";

export type ExamplesRead = components["schemas"]["ExamplesRead"];

export const START_FROM_EXAMPLES = "start-from-examples";

export const EXAMPLES_ID = "create-examples";

const ACCEPTED = ".jsonl,.json,.csv,.tsv,.txt";

const SAMPLE = [
    '{"input": "I was charged twice this month", "expected": "billing"}',
    '{"input": "The app closes when I open settings", "expected": "bug"}',
].join("\n");

export type GoldenStart = {
    examples: string;
    file: string | null;
    instructions: string;
};

export const BLANK_START: GoldenStart = { examples: "", file: null, instructions: "" };

export function examplesProblem(start: GoldenStart): string | undefined {
    return start.examples.trim()
        ? undefined
        : "Write or paste the test examples v0 is scored on, or pick a dataset.";
}

export function startBody(start: GoldenStart): {
    test_examples_text: string | null;
    instructions: string | null;
} {
    return {
        test_examples_text: start.examples.trim() ? start.examples : null,
        instructions: start.instructions.trim() || null,
    };
}

export function useExamplesRead(examples: string) {
    const content = useDebounced(examples.trim() ? examples : "");
    return useQuery({
        queryKey: ["test-examples", "read", content],
        queryFn: () => unwrap(api.POST("/api/test-examples/read", { body: { content } })),
        enabled: content.length > 0,
        placeholderData: keepPreviousData,
        retry: false,
        staleTime: 60_000,
    });
}

export function examplesKey(read: ExamplesRead): string {
    const labels = read.output.contract.labels ?? [];
    return `${START_FROM_EXAMPLES}:${read.output.preset}:${labels.join(",")}`;
}

function readText(read: ExamplesRead): string {
    const labels = read.output.contract.labels ?? [];
    const parts = [read.examples === 1 ? "1 example" : `${count(read.examples)} examples`];
    if (labels.length > 0) {
        parts.push(`${count(labels.length)} labels`);
    }
    if (read.skipped > 0) {
        parts.push(`${count(read.skipped)} skipped: ${read.problems[0] ?? "unreadable"}`);
    }
    return parts.join(" · ");
}

export function GoldenStartRows({
    value,
    required,
    read,
    error,
    onChange,
}: {
    value: GoldenStart;
    required: boolean;
    read: ExamplesRead | undefined;
    error: string | undefined;
    onChange: (value: GoldenStart) => void;
}) {
    const readFile = (files: File[]) => {
        const chosen = files[0];
        if (chosen) {
            chosen.text().then((text) => onChange({ ...value, examples: text, file: chosen.name }));
        }
    };
    return (
        <>
            <FormRow
                id={EXAMPLES_ID}
                label="Test examples"
                align="start"
                tip="The golden set: inputs with the answer each should get, checked by a person. They define the task before any training. Every version is scored on them, and no version trains on them. 20 to 50 is a good start."
            >
                <FormControl width="wide">
                    <DropZone
                        accept={ACCEPTED}
                        onFiles={readFile}
                        title={value.file ?? "Drop a file here"}
                        description="JSON Lines, JSON, CSV or TSV with input and expected"
                    />
                    <Textarea
                        id={EXAMPLES_ID}
                        rows={5}
                        className="max-h-48 font-mono"
                        value={value.examples}
                        placeholder={SAMPLE}
                        aria-invalid={Boolean(error)}
                        onChange={(event) =>
                            onChange({ ...value, examples: event.target.value, file: null })
                        }
                    />
                    {error ? (
                        <p className="text-sm text-destructive">{error}</p>
                    ) : read && value.examples.trim() ? (
                        <p
                            className={`text-sm tabular-nums ${read.skipped > 0 ? "text-warning" : "text-muted-foreground"}`}
                        >
                            {readText(read)}
                        </p>
                    ) : (
                        <p className="text-sm text-muted-foreground">
                            {required
                                ? "v0 is scored on them at once, before there is any data."
                                : "Optional with a dataset: v0 is scored on them and on its held-out rows."}
                        </p>
                    )}
                </FormControl>
            </FormRow>
            <FormRow
                id="create-instructions"
                label="Instructions"
                align="start"
                tip="The system prompt version 0 answers with. Left empty, the task's default."
            >
                <FormControl width="wide">
                    <Textarea
                        id="create-instructions"
                        rows={3}
                        value={value.instructions}
                        placeholder="Read the support ticket and answer with the team that handles it."
                        onChange={(event) =>
                            onChange({ ...value, instructions: event.target.value })
                        }
                    />
                </FormControl>
            </FormRow>
        </>
    );
}
