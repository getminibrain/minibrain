import { IconX } from "@tabler/icons-react";
import {
    Button,
    NumberField,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Switch,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import type {
    ContractInfo,
    PresetInfo,
    PresetsResponse,
    PromotionInfo,
    ThresholdInfo,
} from "~/api/client";
import { metricName } from "~/lib/metrics";

export const EXAMPLE_SCHEMA =
    '{\n  "type": "object",\n  "properties": {\n    "total": { "type": "number" }\n  },\n  "required": ["total"]\n}';

const OPERATORS: ThresholdInfo["op"][] = [">=", "<=", "==", ">", "<"];
const OPERATOR_NAMES: Record<ThresholdInfo["op"], string> = {
    ">=": "at least",
    "<=": "at most",
    "==": "exactly",
    ">": "above",
    "<": "below",
};

export function splitLabels(text: string): string[] {
    return [
        ...new Set(
            text
                .split(/[,\n]/)
                .map((label) => label.trim())
                .filter(Boolean),
        ),
    ];
}

export function joinLabels(labels: string[]): string {
    return labels.join(", ");
}

export function schemaProblem(text: string): string | undefined {
    try {
        const parsed: unknown = JSON.parse(text);
        if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
            return "The schema must be a JSON object.";
        }
        return (parsed as { type?: unknown }).type === "object"
            ? undefined
            : 'The schema must describe an object: "type": "object".';
    } catch (error) {
        return `Not valid JSON: ${error instanceof Error ? error.message : String(error)}`;
    }
}

type AnswerKind = "text" | "labels" | "json";

export type PresetKey = PresetInfo["key"];

export type AnswerChoice = "labels" | "extract" | "rewrite" | "sql" | "answer" | "text" | "json";

type AnswerOption = {
    value: AnswerChoice;
    kind: AnswerKind;
    preset: PresetKey;
    label: string;
    short: string;
    meta: string;
    description: string;
    noun: string;
};

export const ANSWER_CHOICES: AnswerOption[] = [
    {
        value: "labels",
        kind: "labels",
        preset: "classify",
        label: "One of these labels",
        short: "Labels",
        meta: "Classify",
        description: "Exactly one label from a set, scored by accuracy. A classifier.",
        noun: "a classifier",
    },
    {
        value: "extract",
        kind: "json",
        preset: "extract",
        label: "Fields pulled out of the text",
        short: "JSON fields",
        meta: "Extract",
        description: "A JSON object held to a schema, scored field by field. An extractor.",
        noun: "an extractor",
    },
    {
        value: "rewrite",
        kind: "text",
        preset: "rewrite",
        label: "The input rewritten in your style",
        short: "Rewritten text",
        meta: "Rewrite",
        description:
            "The input's facts in your house style, scored against your rewrites. A rewriter.",
        noun: "a rewriter",
    },
    {
        value: "sql",
        kind: "text",
        preset: "sql",
        label: "A SQL query on your database",
        short: "SQL query",
        meta: "Text-to-SQL",
        description:
            "One read-only query that answers the question, scored by running it on your database. A query writer.",
        noun: "a query writer",
    },
    {
        value: "answer",
        kind: "text",
        preset: "answer",
        label: "Answers from your documents, with citations",
        short: "Answers with citations",
        meta: "Answer",
        description:
            "Answers grounded in the chunks its index finds, citing them, scored against your answers. Add its documents on the Index tab.",
        noun: "an answerer",
    },
    {
        value: "text",
        kind: "text",
        preset: "general",
        label: "Free text",
        short: "Free text",
        meta: "Chat assistant",
        description: "Any answer, over a conversation. A chat assistant.",
        noun: "a chat assistant",
    },
    {
        value: "json",
        kind: "json",
        preset: "custom",
        label: "A JSON schema, with your own instructions",
        short: "Custom JSON",
        meta: "Custom",
        description:
            "JSON held to a schema you paste, with instructions and graders you pick. A custom model.",
        noun: "a custom model",
    },
];

const KIND_CHOICES: Record<AnswerKind, AnswerChoice> = {
    labels: "labels",
    json: "extract",
    text: "text",
};

export function answerOption(choice: AnswerChoice): AnswerOption {
    const found = ANSWER_CHOICES.find((item) => item.value === choice);
    if (!found) {
        throw new Error(`No answer choice called ${choice}`);
    }
    return found;
}

function answerKind(contract: ContractInfo): AnswerKind {
    if (contract.labels) {
        return "labels";
    }
    return contract.kind === "json" ? "json" : "text";
}

export function answerChoice(contract: ContractInfo, preset: string): AnswerChoice {
    const kind = answerKind(contract);
    const exact = ANSWER_CHOICES.find((item) => item.kind === kind && item.preset === preset);
    return exact?.value ?? KIND_CHOICES[kind];
}

export function startingSchema(contract: ContractInfo): string {
    return contract.kind === "json" && !contract.labels
        ? JSON.stringify(contract.json_schema, null, 2)
        : EXAMPLE_SCHEMA;
}

export function labelsProblem(text: string): string | undefined {
    return splitLabels(text).length >= 2 ? undefined : "Add at least two labels.";
}

export function draftContract(
    kind: AnswerKind,
    labels: string,
    schema: string,
): ContractInfo | null {
    if (kind === "text") {
        return { kind: "text" };
    }
    if (kind === "labels") {
        return labelsProblem(labels) ? null : { kind: "json", labels: splitLabels(labels) };
    }
    return schemaProblem(schema) ? null : { kind: "json", json_schema: JSON.parse(schema) };
}

export function metricsFor(presets: PresetsResponse | undefined, names: string[]): string[] {
    const known = presets?.graders ?? [];
    return names.flatMap((name) => known.find((item) => item.name === name)?.metrics ?? []);
}

function ThresholdRow({
    threshold,
    metrics,
    onChange,
    onRemove,
}: {
    threshold: ThresholdInfo;
    metrics: string[];
    onChange: (threshold: ThresholdInfo) => void;
    onRemove: () => void;
}) {
    const valid = metrics.includes(threshold.metric);
    const choices = valid ? metrics : [threshold.metric, ...metrics];
    return (
        <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
                <Select
                    value={threshold.metric}
                    onValueChange={(next) =>
                        onChange({ ...threshold, metric: String(next ?? threshold.metric) })
                    }
                >
                    <SelectTrigger aria-label="Metric" className="w-48">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {choices.map((metric) => (
                            <SelectItem key={metric} value={metric}>
                                {metricName(metric)}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
                <Select
                    value={threshold.op}
                    onValueChange={(next) =>
                        onChange({ ...threshold, op: OPERATORS.find((op) => op === next) ?? ">=" })
                    }
                >
                    <SelectTrigger aria-label="Comparison" className="w-32">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {OPERATORS.map((op) => (
                            <SelectItem key={op} value={op}>
                                {OPERATOR_NAMES[op]}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
                <NumberField
                    aria-label="Threshold"
                    value={threshold.value}
                    min={0}
                    max={1}
                    step={0.01}
                    format={{ style: "percent", maximumFractionDigits: 0 }}
                    onValueChange={(value) => onChange({ ...threshold, value: value ?? 0 })}
                    className="w-36"
                />
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            aria-label="Remove threshold"
                            onClick={onRemove}
                        >
                            <IconX aria-hidden="true" />
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>Remove threshold</TooltipContent>
                </Tooltip>
            </div>
            {!valid && <InvalidMetric metric={threshold.metric} metrics={metrics} />}
        </div>
    );
}

function InvalidMetric({ metric, metrics }: { metric: string; metrics: string[] }) {
    return (
        <p className="text-sm text-warning">
            <span className="font-mono">{metric}</span>
            {metrics.length > 0
                ? ` is not a metric these graders produce, so no version could meet it. Pick ${metrics.map(metricName).join(", ")} instead, or remove it.`
                : " is not a metric these graders produce, so no version could meet it. Pick graders first, or remove it."}
        </p>
    );
}

export function invalidThresholds(value: PromotionInfo, metrics: string[]): ThresholdInfo[] {
    return (value.thresholds ?? []).filter((threshold) => !metrics.includes(threshold.metric));
}

export function PromotionEditor({
    id,
    value,
    metrics,
    onChange,
}: {
    id: string;
    value: PromotionInfo;
    metrics: string[];
    onChange: (value: PromotionInfo) => void;
}) {
    const thresholds = value.thresholds ?? [];
    const update = (index: number, next: ThresholdInfo) =>
        onChange({
            ...value,
            thresholds: thresholds.map((item, at) => (at === index ? next : item)),
        });
    const remove = (index: number) =>
        onChange({ ...value, thresholds: thresholds.filter((_, at) => at !== index) });
    const add = () =>
        onChange({
            ...value,
            thresholds: [
                ...thresholds,
                { metric: metrics[0] ?? "label_accuracy", op: ">=", value: 0.85 },
            ],
        });
    return (
        <div id={id} className="flex flex-col gap-2">
            {thresholds.map((threshold, index) => (
                <ThresholdRow
                    key={`${index}:${threshold.metric}`}
                    threshold={threshold}
                    metrics={metrics}
                    onChange={(next) => update(index, next)}
                    onRemove={() => remove(index)}
                />
            ))}
            <div className="flex flex-wrap items-center gap-4">
                <Button type="button" variant="outline" size="sm" onClick={add}>
                    Add threshold
                </Button>
                <label htmlFor={`${id}-beats`} className="flex items-center gap-2">
                    <Switch
                        id={`${id}-beats`}
                        checked={value.beats_live ?? true}
                        onCheckedChange={(checked) => onChange({ ...value, beats_live: checked })}
                    />
                    At least as good as the deployed version on its main metric
                </label>
            </div>
            <GeneralDropRow
                id={id}
                value={value.general_drop ?? null}
                onChange={(general_drop) => onChange({ ...value, general_drop })}
            />
        </div>
    );
}

const GENERAL_DROP = 0.05;

function GeneralDropRow({
    id,
    value,
    onChange,
}: {
    id: string;
    value: number | null;
    onChange: (value: number | null) => void;
}) {
    return (
        <div className="flex flex-wrap items-center gap-2">
            <label htmlFor={`${id}-general`} className="flex items-center gap-2">
                <Switch
                    id={`${id}-general`}
                    checked={value !== null}
                    onCheckedChange={(checked) => onChange(checked ? GENERAL_DROP : null)}
                />
                General ability at most
            </label>
            <NumberField
                aria-label="Points general ability may drop"
                value={value === null ? GENERAL_DROP * 100 : value * 100}
                min={0}
                max={100}
                step={1}
                disabled={value === null}
                onValueChange={(next) => onChange((next ?? 0) / 100)}
                className="w-28"
            />
            <span className={value === null ? "text-muted-foreground" : undefined}>
                points below v0
            </span>
        </div>
    );
}
