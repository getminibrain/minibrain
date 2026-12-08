import { IconRefresh } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    ChipInput,
    ConfirmDialog,
    Field,
    JsonEditor,
    Label,
    RadioGroup,
    RadioGroupItem,
    Textarea,
    useToast,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type ContractInfo,
    type GraderConfig,
    type ModelDetail,
    type SqlDatabaseChoice,
    api,
    unwrap,
} from "~/api/client";
import { FormRow } from "~/components/FormRows";
import { ErrorLine, errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { contractSentence } from "~/lib/judging";
import { DATABASE_PROBLEM, DatabasePicker, databaseChoice, databaseKey } from "./DatabasePicker";
import {
    ANSWER_CHOICES,
    type AnswerChoice,
    type PresetKey,
    answerChoice,
    answerOption,
    draftContract,
    joinLabels,
    schemaProblem,
    splitLabels,
    startingSchema,
} from "./TaskFields";

type Change = { path: string; detail: string; breaking: boolean };
type Pending = {
    contract: ContractInfo;
    preset: PresetKey | null;
    database?: SqlDatabaseChoice;
    changes: Change[];
};
type Asked = { contract: ContractInfo; preset: PresetKey | null; database?: SqlDatabaseChoice };
type Part = "answer" | "rubric";

const JUDGE = "judge";

function useSaved(title: string, onDone: () => void) {
    const client = useQueryClient();
    const toast = useToast();
    return {
        onSuccess: async () => {
            await client.invalidateQueries();
            toast({ title, description: "The next version uses it.", tone: "success" as const });
            onDone();
        },
        onError: (error: unknown) =>
            toast({
                title: `${title.replace(" saved", "")} not saved`,
                description: errorMessage(error),
                tone: "destructive" as const,
            }),
    };
}

function startingLabels(detail: ModelDetail): string {
    const found = detail.contract.labels ?? detail.dataset_version?.labels ?? [];
    return found.join(", ");
}

function Actions({ children }: { children: ReactNode }) {
    return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

export function useContractChange(detail: ModelDetail, onSaved: (saved: ModelDetail) => void) {
    const slug = detail.slug;
    const [pending, setPending] = useState<Pending | null>(null);
    const save = useMutation({
        mutationFn: ({ contract, preset, database, breaking }: Asked & { breaking: boolean }) =>
            unwrap(
                api.PUT("/api/models/{name}/contract", {
                    params: { path: { name: slug } },
                    body: { contract, breaking, preset, database },
                }),
            ),
        onSuccess: onSaved,
    });
    const check = useMutation({
        mutationFn: ({ contract }: Asked) =>
            unwrap(
                api.POST("/api/models/{name}/contract/check", {
                    params: { path: { name: slug } },
                    body: contract,
                }),
            ),
        onSuccess: (found, { contract, preset, database }) => {
            if (found.breaking) {
                setPending({
                    contract,
                    preset,
                    database,
                    changes: found.changes.filter((item) => item.breaking),
                });
            } else {
                save.mutate({ contract, preset, database, breaking: false });
            }
        },
    });
    const confirm = (
        <ConfirmDialog
            open={pending !== null}
            onOpenChange={(open) => !open && setPending(null)}
            title="This is a breaking change"
            description={`${detail.name} has gone live, and apps that call it may stop working: ${(
                pending?.changes ?? []
            )
                .map((change) => `${change.path} ${change.detail}`)
                .join("; ")}. The next version serves the new answers.`}
            confirmLabel="Save the breaking change"
            destructive
            onConfirm={() =>
                pending
                    ? save.mutateAsync({
                          contract: pending.contract,
                          preset: pending.preset,
                          database: pending.database,
                          breaking: true,
                      })
                    : undefined
            }
        />
    );
    return {
        change: (
            contract: ContractInfo,
            preset: PresetKey | null = null,
            database: SqlDatabaseChoice | undefined = undefined,
        ) => check.mutate({ contract, preset, database }),
        pending: check.isPending || save.isPending,
        error: check.error ?? save.error,
        confirm,
    };
}

function ContractEditor({ detail, onDone }: { detail: ModelDetail; onDone: () => void }) {
    const client = useQueryClient();
    const toast = useToast();
    const current = answerChoice(detail.contract, detail.preset);
    const [choice, setChoice] = useState<AnswerChoice>(current);
    const [labels, setLabels] = useState(startingLabels(detail));
    const [schema, setSchema] = useState(startingSchema(detail.contract));
    const startingDatabase = detail.database ? databaseKey(detail.database) : null;
    const [database, setDatabase] = useState<string | null>(startingDatabase);
    const option = answerOption(choice);
    const queries = choice === "sql";
    const kind = option.kind;
    const next = draftContract(kind, labels, schema);
    const initial = draftContract(
        answerOption(current).kind,
        startingLabels(detail),
        startingSchema(detail.contract),
    );
    const unchanged =
        choice === current &&
        JSON.stringify(next) === JSON.stringify(initial) &&
        (!queries || database === startingDatabase);
    const problem =
        kind === "labels" && !next
            ? "At least two labels."
            : kind === "json"
              ? schemaProblem(schema)
              : undefined;
    const noun = option.noun;
    const changer = useContractChange(detail, async (saved) => {
        await client.invalidateQueries();
        toast({
            title: "Answers saved",
            description:
                saved.preset === detail.preset
                    ? "The next version uses them."
                    : `${saved.name} is ${noun} now. The next version uses its answers.`,
            tone: "success",
        });
        onDone();
    });
    return (
        <div className="flex flex-col gap-3">
            <RadioGroup
                aria-label="Answers"
                value={choice}
                onValueChange={(value) =>
                    setChoice(ANSWER_CHOICES.find((item) => item.value === value)?.value ?? choice)
                }
                className="flex flex-col gap-3"
            >
                {ANSWER_CHOICES.map((item) => (
                    <Label key={item.value} className="flex items-start gap-2 font-normal">
                        <RadioGroupItem value={item.value} className="mt-0.5" />
                        <span className="flex flex-col">
                            <span>{item.label}</span>
                            <span className="text-sm text-muted-foreground">
                                {item.description}
                            </span>
                        </span>
                    </Label>
                ))}
            </RadioGroup>
            {kind === "labels" && (
                <Field
                    id="contract-labels"
                    label="Labels"
                    error={problem}
                    hint="Labels found in the data join the set on the next version."
                >
                    <ChipInput
                        id="contract-labels"
                        invalid={Boolean(problem)}
                        className="max-h-48"
                        value={splitLabels(labels)}
                        placeholder="Type a label, then Enter"
                        onValueChange={(next) => setLabels(joinLabels(next))}
                    />
                </Field>
            )}
            {kind === "json" && (
                <Field
                    id="contract-schema"
                    label="JSON schema"
                    error={problem}
                    hint="Every answer is decoded to match it. Adding optional fields later is free."
                >
                    <JsonEditor
                        id="contract-schema"
                        aria-invalid={problem ? true : undefined}
                        value={schema}
                        onValueChange={setSchema}
                        minLines={8}
                        maxLines={18}
                    />
                </Field>
            )}
            {queries && (
                <Field
                    id="contract-database"
                    label="Database"
                    error={database ? undefined : DATABASE_PROBLEM}
                    hint="Its tables and columns are shown to the model, and both queries of every held-out row run on it, read-only."
                >
                    <DatabasePicker
                        id="contract-database"
                        value={database}
                        onChange={setDatabase}
                    />
                </Field>
            )}
            {queries && detail.database && database === startingDatabase && (
                <SchemaPreview detail={detail} />
            )}
            <p className="text-sm text-muted-foreground">
                {detail.went_live
                    ? "It has gone live: removing or renaming what apps rely on, or switching the kind of answer, needs a confirmation."
                    : "Free to change until a version goes live."}
            </p>
            <Actions>
                <Button
                    disabled={!next || unchanged || (queries && !database)}
                    loading={changer.pending}
                    onClick={() =>
                        next &&
                        changer.change(
                            next,
                            option.preset,
                            queries ? databaseChoice(database) : undefined,
                        )
                    }
                >
                    Save
                </Button>
                <Button variant="ghost" onClick={onDone}>
                    Cancel
                </Button>
                <ErrorLine error={changer.error} />
            </Actions>
            {changer.confirm}
        </div>
    );
}

function SchemaPreview({ detail }: { detail: ModelDetail }) {
    const client = useQueryClient();
    const toast = useToast();
    const found = detail.database;
    const reread = useMutation({
        mutationFn: () =>
            unwrap(
                api.PUT("/api/models/{name}/database", {
                    params: { path: { name: detail.slug } },
                    body: databaseChoice(found ? databaseKey(found) : null) ?? {},
                }),
            ),
        onSuccess: async (saved) => {
            await client.invalidateQueries();
            toast({
                title: "Schema read again",
                description: `${saved.database?.tables ?? 0} tables. The next version sees them.`,
                tone: "success",
            });
        },
    });
    if (!found) {
        return null;
    }
    const trimmed = found.shown < found.tables;
    return (
        <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm text-muted-foreground tabular-nums">
                    {trimmed
                        ? `${found.shown} of ${found.tables} tables shown with their columns; the rest by name.`
                        : `${found.tables} ${found.tables === 1 ? "table" : "tables"}, as the model sees them.`}
                </span>
                <Button
                    variant="outline"
                    size="sm"
                    loading={reread.isPending}
                    onClick={() => reread.mutate()}
                >
                    <IconRefresh aria-hidden="true" />
                    Read the schema again
                </Button>
            </div>
            <pre className="max-h-48 overflow-auto rounded-md border bg-muted px-3 py-2 font-mono text-sm whitespace-pre-wrap">
                {found.schema_text}
            </pre>
            <ErrorLine error={reread.error} />
        </div>
    );
}

function RubricEditor({ detail, onDone }: { detail: ModelDetail; onDone: () => void }) {
    const [rubric, setRubric] = useState(detail.judge.rubric ?? detail.judge.default_rubric ?? "");
    const save = useMutation({
        mutationFn: (graders: GraderConfig[]) =>
            unwrap(
                api.PUT("/api/models/{name}/graders", {
                    params: { path: { name: detail.slug } },
                    body: { graders },
                }),
            ),
        ...useSaved("Rubric saved", onDone),
    });
    const configs: GraderConfig[] = detail.graders.map((item) =>
        item.name === JUDGE ? { name: JUDGE, rubric: rubric.trim() } : { name: item.name },
    );
    const unchanged = rubric.trim() === (detail.judge.rubric ?? detail.judge.default_rubric ?? "");
    return (
        <div className="flex flex-col gap-3">
            <Textarea
                id="judge-rubric"
                aria-label="Judge rubric"
                className="min-h-32"
                value={rubric}
                onChange={(event) => setRubric(event.target.value)}
            />
            <Actions>
                <Button
                    disabled={!rubric.trim() || unchanged}
                    loading={save.isPending}
                    onClick={() => save.mutate(configs)}
                >
                    Save
                </Button>
                <Button variant="ghost" onClick={onDone}>
                    Cancel
                </Button>
                <ErrorLine error={save.error} />
            </Actions>
        </div>
    );
}

function JudgedRow({
    part,
    label,
    summary,
    open,
    editable,
    onToggle,
    children,
}: {
    part: Part;
    label: string;
    summary: ReactNode;
    open: boolean;
    editable: boolean;
    onToggle: () => void;
    children: ReactNode;
}) {
    return (
        <FormRow label={label} align="start">
            <div id={`judged-${part}`} className="flex w-full min-w-0 flex-col gap-3">
                <div className="flex min-h-8 items-center justify-between gap-3">
                    <span className="line-clamp-3 min-w-0 whitespace-pre-wrap">{summary}</span>
                    {editable && (
                        <Button
                            variant="outline"
                            aria-expanded={open}
                            aria-controls={`judged-${part}-editor`}
                            onClick={onToggle}
                        >
                            {open ? "Close" : "Edit"}
                        </Button>
                    )}
                </div>
                {open && <div id={`judged-${part}-editor`}>{children}</div>}
            </div>
        </FormRow>
    );
}

export function AnswersRow({ detail }: { detail: ModelDetail }) {
    const can = useCan();
    const [open, setOpen] = useState(false);
    return (
        <JudgedRow
            part="answer"
            label="Answers"
            summary={contractSentence(
                detail.contract,
                detail.contract_number,
                detail.preset,
                detail.database,
            )}
            open={open}
            editable={can.build}
            onToggle={() => setOpen(!open)}
        >
            <ContractEditor
                key={JSON.stringify(detail.contract)}
                detail={detail}
                onDone={() => setOpen(false)}
            />
        </JudgedRow>
    );
}

export function RubricRow({ detail }: { detail: ModelDetail }) {
    const can = useCan();
    const [open, setOpen] = useState(false);
    if (!detail.graders.some((item) => item.name === JUDGE)) {
        return null;
    }
    return (
        <JudgedRow
            part="rubric"
            label="Judge rubric"
            summary={detail.judge.rubric ?? detail.judge.default_rubric ?? ""}
            open={open}
            editable={can.build}
            onToggle={() => setOpen(!open)}
        >
            <RubricEditor
                key={JSON.stringify(detail.graders)}
                detail={detail}
                onDone={() => setOpen(false)}
            />
        </JudgedRow>
    );
}
