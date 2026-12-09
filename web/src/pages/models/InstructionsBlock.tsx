import { IconPencil, IconRestore, IconScript } from "@tabler/icons-react";
import { Button } from "obp-ui";
import { usePresets, useSqlDatabases } from "~/api/queries";
import { FormControl, FormRow } from "~/components/FormRows";
import { InstructionsField } from "~/components/InstructionsField";
import { SkeletonText } from "~/components/Skeletons";
import { databaseKey } from "./DatabasePicker";
import type { OutputDraft } from "./OutputField";
import { PickFooter, PickFrame, PickHeader, PickTile } from "./PickCard";
import { answerOption, splitLabels } from "./TaskFields";
import { MAX_INSTRUCTIONS } from "./detail/train/instructions";

const INSTRUCTIONS_ID = "create-instructions";

type TaskDefault = { text: string; preview: string } | null;

function prettySchema(schema: string): string {
    try {
        return JSON.stringify(JSON.parse(schema), null, 2);
    } catch {
        return schema;
    }
}

function schemaFields(schema: string): string {
    try {
        const fields = Object.keys(JSON.parse(schema).properties ?? {});
        return fields.length > 0 ? fields.join(", ") : "the schema above";
    } catch {
        return "the schema above";
    }
}

function filled(template: string, values: Record<string, string>): string {
    return Object.entries(values)
        .reduce((text, [placeholder, value]) => text.replaceAll(placeholder, value), template)
        .trim();
}

function fullText(template: string, draft: OutputDraft, dialect: string | null): string {
    return filled(template, {
        "{labels}": splitLabels(draft.labels).join("\n"),
        "{schema}": prettySchema(draft.schema),
        ...(dialect ? { "{dialect}": dialect } : {}),
    });
}

function previewText(template: string, draft: OutputDraft, dialect: string | null): string {
    return filled(template, {
        "{labels}": splitLabels(draft.labels).join(", "),
        "{schema}": schemaFields(draft.schema),
        "{dialect}": dialect ?? "SQL",
        "{database}": "(read from the database)",
    }).replaceAll(/\n\s*\n/g, "\n");
}

export function useTaskDefault(draft: OutputDraft): { value: TaskDefault; loading: boolean } {
    const presets = usePresets();
    const databases = useSqlDatabases(draft.choice === "sql");
    const option = answerOption(draft.choice);
    const template = presets.data?.presets.find((item) => item.key === option.preset)?.prompts[
        option.kind
    ];
    const dialect =
        databases.data?.find((item) => databaseKey(item) === draft.database)?.dialect ?? null;
    if (template === undefined) {
        return { value: null, loading: presets.isLoading };
    }
    return {
        value: {
            text: fullText(template, draft, dialect),
            preview: previewText(template, draft, dialect),
        },
        loading: false,
    };
}

export function storedInstructions(edited: string | null, fallback: TaskDefault): string | null {
    const text = edited?.trim() ?? "";
    return text === "" || text === fallback?.text.trim() ? null : text;
}

function focusEdit() {
    window.requestAnimationFrame(() => document.getElementById(INSTRUCTIONS_ID)?.focus());
}

function DefaultPreview({ fallback, loading }: { fallback: TaskDefault; loading: boolean }) {
    if (loading) {
        return <SkeletonText label="Loading the task's default" lines={2} />;
    }
    return (
        <p className="line-clamp-3 whitespace-pre-line">
            {fallback?.preview ?? "The preset's instructions for this output."}
        </p>
    );
}

export function InstructionsRow({
    value,
    fallback,
    loading,
    onChange,
}: {
    value: string | null;
    fallback: TaskDefault;
    loading: boolean;
    onChange: (next: string | null) => void;
}) {
    const reset = () => {
        onChange(null);
        focusEdit();
    };
    return (
        <FormRow
            id={INSTRUCTIONS_ID}
            label="Instructions"
            align="card"
            tip="The system prompt version 0 answers with. Unedited, the task's default is used and follows the output, its labels and schema."
        >
            <FormControl width="full">
                <PickFrame label="Instructions">
                    <PickHeader
                        logo={
                            <PickTile>
                                <IconScript />
                            </PickTile>
                        }
                        title={value === null ? "The task's default" : "Your instructions"}
                        facts={
                            value === null ? (
                                <DefaultPreview fallback={fallback} loading={loading} />
                            ) : (
                                "Used instead of the task's default."
                            )
                        }
                        action={
                            value === null ? (
                                <Button
                                    id={INSTRUCTIONS_ID}
                                    type="button"
                                    variant="outline"
                                    aria-label="Edit instructions"
                                    disabled={loading}
                                    onClick={() => onChange(fallback?.text ?? "")}
                                >
                                    <IconPencil aria-hidden="true" />
                                    Edit
                                </Button>
                            ) : (
                                <Button type="button" variant="outline" onClick={reset}>
                                    <IconRestore aria-hidden="true" />
                                    Reset to default
                                </Button>
                            )
                        }
                    />
                    {value !== null && (
                        <PickFooter>
                            <InstructionsField
                                id={INSTRUCTIONS_ID}
                                autoFocus
                                value={value}
                                maxLength={MAX_INSTRUCTIONS}
                                onChange={onChange}
                            />
                        </PickFooter>
                    )}
                </PickFrame>
            </FormControl>
        </FormRow>
    );
}
