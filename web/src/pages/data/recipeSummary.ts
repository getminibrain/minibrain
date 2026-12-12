import { count } from "~/lib/format";
import type { Cleanup } from "./cleanup";
import { type ColumnMapping, shapeOf } from "./mapping";
import { CHUNK_DEFAULTS, NEAR_DEFAULT, type Steps, findStep } from "./steps";

export type StepTone = "muted" | "warning" | "destructive";

export type Summary = { text: string; tone?: StepTone; active?: boolean };

const NOTHING = "Nothing changed";

function plural(amount: number, one: string, many: string): string {
    return `${count(amount)} ${amount === 1 ? one : many}`;
}

function joined(parts: (string | false | null | undefined)[], empty: string): string {
    const kept = parts.filter((part): part is string => Boolean(part));
    return kept.length > 0 ? kept.join(" · ") : empty;
}

function made(parts: (string | false | null | undefined)[], empty: string): Summary {
    const text = joined(parts, empty);
    return { text, active: text !== empty };
}

export function rowsSummary(mapping: ColumnMapping): Summary {
    const pair = shapeOf(mapping) === "pair";
    return made(
        [
            pair && mapping.skip_empty && "Skips rows without an answer",
            mapping.filters.length > 0 && plural(mapping.filters.length, "filter", "filters"),
            mapping.hold_out.length > 0 &&
                plural(mapping.hold_out.length, "hold-out rule", "hold-out rules"),
        ],
        "Every row",
    );
}

export function labelsSummary(cleanup: Cleanup): Summary {
    return made(
        [
            cleanup.conflicts === "common" && "Most common of several",
            cleanup.conflicts === "drop" && "Drops inputs with several",
            Boolean(cleanup.per_label) && `At most ${count(cleanup.per_label ?? 0)} a label`,
            Boolean(cleanup.rare) && `Drops labels under ${count(cleanup.rare ?? 0)} rows`,
        ],
        "As they are",
    );
}

export function textSummary(steps: Steps, cleanup: Cleanup | null): Summary {
    const chunk = findStep(steps.steps, "chunk");
    const near = findStep(steps.steps, "dedupe_near");
    return made(
        [
            findStep(steps.steps, "strip_html") && "Strips HTML",
            chunk && `Splits past ${count(chunk.size ?? CHUNK_DEFAULTS.size)} characters`,
            !chunk &&
                Boolean(cleanup?.max_tokens) &&
                `Drops inputs past ${count(cleanup?.max_tokens ?? 0)} tokens`,
            near &&
                `Drops near duplicates, ${Math.round((near.threshold ?? NEAR_DEFAULT) * 100)}% alike`,
        ],
        NOTHING,
    );
}

export function personalSummary(
    steps: Steps,
    cleanup: Cleanup | null,
    problem: string | null,
): Summary {
    if (problem) {
        return { text: problem, tone: "destructive" };
    }
    const scrub = findStep(steps.steps, "pii_scrub");
    const acted = Object.values(scrub?.actions ?? {}).filter((action) => action !== "keep");
    return made(
        [
            cleanup?.personal_data === "mask" && "Masks emails and numbers",
            cleanup?.personal_data === "drop" && "Drops rows with emails and numbers",
            scrub && `Scrubs ${plural(acted.length, "kind", "kinds")} on save`,
            steps.recognisers.length > 0 && plural(steps.recognisers.length, "pattern", "patterns"),
        ],
        NOTHING,
    );
}
