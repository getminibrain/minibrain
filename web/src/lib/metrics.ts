import type { VersionInfo } from "~/api/client";

type Split = NonNullable<VersionInfo["held_out"]>;

const NAMES: Record<string, string> = {
    label_accuracy: "Label accuracy",
    macro_f1: "Macro F1",
    exact_match: "Exact match",
    json_valid: "JSON valid",
    json_field_match: "JSON field match",
    text_similarity: "Text similarity",
    judge: "Judge score",
    execution_match: "Execution match",
    sql_match: "SQL match",
    citation_support: "Citation support",
    cited: "Cited",
    in_label_set: "In the label set",
};

export function metricName(metric: string | null | undefined): string {
    if (!metric) {
        return "Score";
    }
    return NAMES[metric] ?? metric.replaceAll("_", " ");
}

const SHORT_NAMES: Record<string, string> = { label_accuracy: "Accuracy" };

export function shortMetricName(metric: string | null | undefined): string {
    return (metric && SHORT_NAMES[metric]) || metricName(metric);
}

export function metricOf(
    split: Split | null | undefined,
    metric: string | null | undefined,
): number | null {
    if (!split || !metric) {
        return null;
    }
    return split.scores.find((item) => item.metric === metric)?.value ?? null;
}
