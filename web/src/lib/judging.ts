import type {
    ContractInfo,
    PromotionInfo,
    RuleCheck,
    SqlDatabaseInfo,
    ThresholdInfo,
} from "~/api/client";
import { metricName } from "~/lib/metrics";

const OPERATOR_WORDS: Record<ThresholdInfo["op"], string> = {
    ">=": "at least",
    "<=": "at most",
    "==": "exactly",
    ">": "above",
    "<": "below",
};

const SHOWN_LABELS = 6;

function sentence(text: string): string {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}

function joined(parts: string[]): string {
    if (parts.length < 2) {
        return parts.join("");
    }
    return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

function wholePercent(value: number): string {
    return `${Math.round(value * 100)}%`;
}

export function targetPercent(value: number): string {
    return `${Number((value * 100).toFixed(1))}%`;
}

export function contractSentence(
    contract: ContractInfo,
    number: number,
    preset: string,
    database?: SqlDatabaseInfo | null,
): string {
    if (contract.labels) {
        const shown = contract.labels.slice(0, SHOWN_LABELS).join(", ");
        const more = contract.labels.length > SHOWN_LABELS ? ", …" : "";
        return `One label of ${contract.labels.length}: ${shown}${more}. Contract ${number}.`;
    }
    if (contract.kind === "json") {
        const fields = Object.keys(
            (contract.json_schema?.properties as Record<string, unknown> | undefined) ?? {},
        );
        if (preset === "extract" && fields.length > 0) {
            return `Fields pulled out of the text as JSON: ${joined(fields)}. Contract ${number}.`;
        }
        return `JSON that fits a schema${fields.length > 0 ? ` with ${joined(fields)}` : ""}. Contract ${number}.`;
    }
    if (preset === "sql") {
        return database
            ? `One SQL query on ${database.name} (${database.dialect}), scored by running it.`
            : "One SQL query, scored by running it on a database.";
    }
    if (preset === "answer") {
        return "Free text grounded in the chunks its index finds, citing them as [1], [2].";
    }
    if (preset === "rewrite") {
        return "The input rewritten in your house style, as free text.";
    }
    return preset === "general" ? "Free text, over a conversation." : "Free text.";
}

function scored(value: number | null | undefined): string {
    return value === null || value === undefined ? "no score" : wholePercent(value);
}

export function checkSentence(check: RuleCheck): string {
    const metric = metricName(check.metric).toLowerCase();
    if (!check.metric) {
        return sentence(check.detail);
    }
    if (check.live === null || check.live === undefined) {
        const wanted = `${metric} ${OPERATOR_WORDS[check.op ?? ">="]} ${scored(check.target)}`;
        const found =
            check.actual === null || check.actual === undefined
                ? check.detail
                : `it is ${scored(check.actual)}`;
        return sentence(`${wanted}: ${found}`);
    }
    if (check.target === null || check.target === undefined) {
        return `Beats the live v${check.live}: it has no ${metric} to compare with.`;
    }
    return `Beats the live v${check.live} on ${metric}: ${scored(check.actual)} against ${scored(check.target)}.`;
}

const OPERATOR_SIGNS: Record<ThresholdInfo["op"], string> = {
    ">=": "≥",
    "<=": "≤",
    "==": "=",
    ">": ">",
    "<": "<",
};

const MISSED_WORDS: Record<ThresholdInfo["op"], string> = {
    ">=": "below",
    "<=": "above",
    "==": "not",
    ">": "not above",
    "<": "not below",
};

function targetText(value: number): string {
    return value <= 1 ? wholePercent(value) : String(value);
}

export function ruleText(rule: PromotionInfo): string {
    const parts = (rule.thresholds ?? []).map(
        (item) => `${metricName(item.metric)} ${OPERATOR_SIGNS[item.op]} ${targetText(item.value)}`,
    );
    if (rule.target !== null && rule.target !== undefined && (rule.requires_target ?? true)) {
        parts.unshift(`meets the ${targetPercent(rule.target)} target`);
    }
    if (rule.beats_live ?? true) {
        parts.push("better than live");
    }
    const text = parts.join(", ");
    return text ? `${text.charAt(0).toUpperCase()}${text.slice(1)}` : "None";
}

function isLiveCheck(check: RuleCheck): boolean {
    return check.live !== null && check.live !== undefined;
}

export function missedText(checks: RuleCheck[]): string | null {
    const failed = checks.filter((check) => !check.passed);
    const threshold = failed.find((check) => !isLiveCheck(check) && check.metric);
    if (threshold) {
        const metric = metricName(threshold.metric).toLowerCase();
        if (threshold.actual === null || threshold.actual === undefined) {
            return `no ${metric} score`;
        }
        return `${metric} ${MISSED_WORDS[threshold.op ?? ">="]} ${targetText(threshold.target ?? 0)}`;
    }
    const behind = failed.find(isLiveCheck);
    return behind ? `worse than live v${behind.live}` : (failed[0]?.detail ?? null);
}
