import {
    IconBraces,
    IconCheck,
    IconMessages,
    IconQuote,
    IconSql,
    IconTag,
    IconTextScan2,
    IconWriting,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import {
    Badge,
    Button,
    ChipInput,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    JsonEditor,
    RadioCard,
    RadioCards,
    Tip,
} from "obp-ui";
import { useState } from "react";
import {
    type ContractInfo,
    type OutputSuggestion,
    type SqlDatabaseChoice,
    api,
    unwrap,
} from "~/api/client";
import { FormControl, FormError, FormRow } from "~/components/FormRows";
import { SkeletonText } from "~/components/Skeletons";
import { DATABASE_PROBLEM, DatabasePicker, databaseChoice } from "./DatabasePicker";
import { ChangeButton, PickFooter, PickFrame, PickHeader, PickTile } from "./PickCard";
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

const OUTPUT_ICONS: Record<AnswerChoice, TablerIcon> = {
    labels: IconTag,
    extract: IconTextScan2,
    rewrite: IconWriting,
    sql: IconSql,
    answer: IconQuote,
    text: IconMessages,
    json: IconBraces,
};

export type OutputDraft = {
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

function sentence(text: string): string {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

function OutputIcon({ choice }: { choice: AnswerChoice }) {
    const Icon = OUTPUT_ICONS[choice];
    return <Icon aria-hidden="true" />;
}

function OutputTitle({ choice }: { choice: AnswerChoice }) {
    const option = answerOption(choice);
    return (
        <>
            {option.short}
            <span className="font-normal text-muted-foreground">{` · ${option.meta}`}</span>
        </>
    );
}

function SuggestedBadge({ basis }: { basis: string | null }) {
    return (
        <Tip tip={basis ? `Suggested: ${basis}.` : null}>
            <Badge variant="info" className="shrink-0">
                Suggested
            </Badge>
        </Tip>
    );
}

function OutputFacts({
    draft,
    loading,
    waiting,
}: {
    draft: OutputDraft;
    loading: boolean;
    waiting: boolean;
}) {
    if (loading) {
        return <SkeletonText label="Reading the dataset's answers" lines={1} className="w-64" />;
    }
    const other =
        draft.suggested && draft.basis && draft.choice !== draft.suggested
            ? `The data suggests ${answerOption(draft.suggested).short}: ${draft.basis}.`
            : null;
    return (
        <>
            <span className="block">{answerOption(draft.choice).description}</span>
            {waiting && <span className="block">Picking a dataset suggests one.</span>}
            {other && <span className="block">{other}</span>}
        </>
    );
}

function OutputDialog({
    open,
    draft,
    onOpenChange,
    onPick,
}: {
    open: boolean;
    draft: OutputDraft;
    onOpenChange: (open: boolean) => void;
    onPick: (choice: AnswerChoice) => void;
}) {
    const [choice, setChoice] = useState(draft.choice);
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-3xl">
                <DialogHeader>
                    <DialogTitle>Choose the output</DialogTitle>
                    <DialogDescription>
                        What the model answers with, and the preset that scores it.
                    </DialogDescription>
                </DialogHeader>
                <RadioCards
                    aria-label="Output"
                    value={choice}
                    onValueChange={(next) =>
                        setChoice(
                            ANSWER_CHOICES.find((item) => item.value === next)?.value ?? choice,
                        )
                    }
                >
                    {ANSWER_CHOICES.map((item) => {
                        const suggested = item.value === draft.suggested;
                        return (
                            <RadioCard
                                key={item.value}
                                value={item.value}
                                icon={<OutputIcon choice={item.value} />}
                                title={<OutputTitle choice={item.value} />}
                                badge={
                                    suggested ? <Badge variant="info">Suggested</Badge> : undefined
                                }
                                description={item.description}
                            >
                                {suggested && draft.basis && (
                                    <span className="text-muted-foreground">
                                        {sentence(draft.basis)}
                                    </span>
                                )}
                            </RadioCard>
                        );
                    })}
                </RadioCards>
                <DialogFooter>
                    <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                        <IconX aria-hidden="true" />
                        Cancel
                    </Button>
                    <Button type="button" onClick={() => onPick(choice)}>
                        <IconCheck aria-hidden="true" />
                        Done
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function OutputDetail({
    draft,
    error,
    onChange,
}: {
    draft: OutputDraft;
    error: string | undefined;
    onChange: (draft: OutputDraft) => void;
}) {
    const kind = answerOption(draft.choice).kind;
    if (draft.choice === "sql") {
        return (
            <PickFooter>
                <label htmlFor={OUTPUT_DETAIL_ID} className="text-sm text-muted-foreground">
                    The database its queries run on, read-only
                </label>
                <DatabasePicker
                    id={OUTPUT_DETAIL_ID}
                    value={draft.database}
                    invalid={Boolean(error) && !draft.database}
                    onChange={(database) => onChange({ ...draft, database })}
                />
            </PickFooter>
        );
    }
    if (kind === "labels") {
        return (
            <PickFooter>
                <ChipInput
                    id={OUTPUT_DETAIL_ID}
                    aria-label="Labels"
                    invalid={Boolean(error)}
                    className="max-h-48"
                    value={splitLabels(draft.labels)}
                    placeholder="Type a label, then Enter"
                    onValueChange={(labels) => onChange({ ...draft, labels: joinLabels(labels) })}
                />
            </PickFooter>
        );
    }
    if (kind === "json") {
        return (
            <PickFooter>
                <JsonEditor
                    id={OUTPUT_DETAIL_ID}
                    aria-label="JSON schema"
                    aria-invalid={error ? true : undefined}
                    value={draft.schema}
                    onValueChange={(schema) => onChange({ ...draft, schema })}
                    minLines={6}
                    maxLines={14}
                />
            </PickFooter>
        );
    }
    return null;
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
    const [open, setOpen] = useState(false);
    const [opened, setOpened] = useState(0);
    const show = () => {
        setOpened((times) => times + 1);
        setOpen(true);
    };
    const pick = (choice: AnswerChoice) => {
        setOpen(false);
        if (choice !== draft.choice) {
            onChange({ ...draft, choice });
        }
    };
    return (
        <FormRow
            id={OUTPUT_ID}
            label="Output"
            align="card"
            tip="What the model answers with, and the preset that scores it. Version 0 is scored on it; change it later in Evaluation, How it's scored."
        >
            <FormControl width="full">
                <PickFrame label="Output">
                    <PickHeader
                        logo={
                            <PickTile>
                                <OutputIcon choice={draft.choice} />
                            </PickTile>
                        }
                        title={<OutputTitle choice={draft.choice} />}
                        badge={
                            !loading && draft.choice === draft.suggested ? (
                                <SuggestedBadge basis={draft.basis} />
                            ) : undefined
                        }
                        facts={<OutputFacts draft={draft} loading={loading} waiting={waiting} />}
                        action={
                            <ChangeButton id={OUTPUT_ID} label="Change output" onClick={show} />
                        }
                    />
                    <OutputDetail draft={draft} error={error} onChange={onChange} />
                </PickFrame>
                <OutputDialog
                    key={opened}
                    open={open}
                    draft={draft}
                    onOpenChange={setOpen}
                    onPick={pick}
                />
                <FormError text={error} />
            </FormControl>
        </FormRow>
    );
}
