import { useQuery } from "@tanstack/react-query";
import { ChipInput, JsonEditor, PickSelect } from "obp-ui";
import {
    type ContractInfo,
    type OutputSuggestion,
    type SqlDatabaseChoice,
    api,
    unwrap,
} from "~/api/client";
import { FormControl, FormError, FormHint, FormRow } from "~/components/FormRows";
import { SkeletonText } from "~/components/Skeletons";
import { DATABASE_PROBLEM, DatabasePicker, databaseChoice } from "./DatabasePicker";
import {
    ANSWER_CHOICES,
    type AnswerChoice,
    EXAMPLE_SCHEMA,
    type PresetKey,
    answerChoice,
    answerOption,
    draftContract,
    joinLabels,
    labelsProblem,
    schemaProblem,
    splitLabels,
    startingSchema,
} from "./TaskFields";

const OUTPUT_ID = "create-output";

export const OUTPUT_DETAIL_ID = "create-output-detail";

type OutputDraft = {
    dataset: string | null;
    choice: AnswerChoice;
    labels: string;
    schema: string;
    suggested: AnswerChoice | null;
    basis: string | null;
    database: string | null;
};

export const BLANK_OUTPUT: OutputDraft = {
    dataset: null,
    choice: "text",
    labels: "",
    schema: EXAMPLE_SCHEMA,
    suggested: null,
    basis: null,
    database: null,
};

export function useOutputSuggestion(slug: string | null) {
    return useQuery({
        queryKey: ["datasets", slug, "output"],
        queryFn: () =>
            unwrap(
                api.GET("/api/datasets/{slug}/output", { params: { path: { slug: slug ?? "" } } }),
            ),
        enabled: slug !== null,
        retry: false,
        staleTime: 60_000,
    });
}

export function suggestedDraft(dataset: string, suggestion: OutputSuggestion): OutputDraft {
    const choice = answerChoice(suggestion.contract, suggestion.preset);
    return {
        dataset,
        choice,
        labels: (suggestion.contract.labels ?? []).join(", "),
        schema: startingSchema(suggestion.contract),
        suggested: choice,
        basis: suggestion.basis,
        database: null,
    };
}

export function outputProblem(draft: OutputDraft): string | undefined {
    const kind = answerOption(draft.choice).kind;
    if (draft.choice === "sql" && !draft.database) {
        return DATABASE_PROBLEM;
    }
    if (kind === "labels") {
        return labelsProblem(draft.labels);
    }
    return kind === "json" ? schemaProblem(draft.schema) : undefined;
}

export function outputBody(draft: OutputDraft): {
    preset: PresetKey;
    contract?: ContractInfo;
    database?: SqlDatabaseChoice;
} {
    const option = answerOption(draft.choice);
    const contract = draftContract(option.kind, draft.labels, draft.schema);
    if (!contract) {
        return { preset: "general" };
    }
    if (option.preset === "sql") {
        return { preset: option.preset, database: databaseChoice(draft.database) };
    }
    return option.kind === "text" ? { preset: option.preset } : { preset: option.preset, contract };
}

function SuggestionLine({
    draft,
    loading,
    waiting,
}: {
    draft: OutputDraft;
    loading: boolean;
    waiting: boolean;
}) {
    if (loading) {
        return <SkeletonText label="Reading the dataset's answers" lines={1} className="text-sm" />;
    }
    if (waiting) {
        return <FormHint>Pick a dataset and the output is suggested from its answers.</FormHint>;
    }
    if (!draft.suggested || !draft.basis) {
        return null;
    }
    const text =
        draft.choice === draft.suggested
            ? `Suggested: ${draft.basis}.`
            : `The data suggests ${answerOption(draft.suggested).short}: ${draft.basis}.`;
    return <FormHint>{text}</FormHint>;
}

export function OutputField({
    draft,
    loading,
    waiting = false,
    error,
    onChange,
}: {
    draft: OutputDraft;
    loading: boolean;
    waiting?: boolean;
    error: string | undefined;
    onChange: (draft: OutputDraft) => void;
}) {
    const kind = answerOption(draft.choice).kind;
    return (
        <FormRow
            id={OUTPUT_ID}
            label="Output"
            align="start"
            tip="What the model answers with, and the preset that scores it. Version 0 is scored on it; change it later in Evaluation, How it's scored."
        >
            <FormControl width="wide">
                <PickSelect
                    id={OUTPUT_ID}
                    compact
                    value={draft.choice}
                    onChange={(next) =>
                        onChange({
                            ...draft,
                            choice:
                                ANSWER_CHOICES.find((item) => item.value === next)?.value ??
                                draft.choice,
                        })
                    }
                    options={ANSWER_CHOICES.map((item) => ({
                        value: item.value,
                        label: item.short,
                        meta:
                            item.value === draft.suggested ? `${item.meta} · suggested` : item.meta,
                        description: item.description,
                    }))}
                />
                <SuggestionLine draft={draft} loading={loading} waiting={waiting} />
                {draft.choice === "sql" && (
                    <FormHint>The database its queries run on, read-only:</FormHint>
                )}
                {draft.choice === "sql" && (
                    <DatabasePicker
                        id={OUTPUT_DETAIL_ID}
                        value={draft.database}
                        invalid={Boolean(error) && !draft.database}
                        onChange={(database) => onChange({ ...draft, database })}
                    />
                )}
                {kind === "labels" && (
                    <ChipInput
                        id={OUTPUT_DETAIL_ID}
                        aria-label="Labels"
                        invalid={Boolean(error)}
                        className="max-h-48"
                        value={splitLabels(draft.labels)}
                        placeholder="Type a label, then Enter"
                        onValueChange={(labels) =>
                            onChange({ ...draft, labels: joinLabels(labels) })
                        }
                    />
                )}
                {kind === "json" && (
                    <JsonEditor
                        id={OUTPUT_DETAIL_ID}
                        aria-label="JSON schema"
                        aria-invalid={error ? true : undefined}
                        value={draft.schema}
                        onValueChange={(schema) => onChange({ ...draft, schema })}
                        minLines={6}
                        maxLines={14}
                    />
                )}
                <FormError text={error} />
            </FormControl>
        </FormRow>
    );
}
