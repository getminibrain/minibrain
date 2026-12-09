import type { components } from "~/api/schema";
import { count } from "~/lib/format";

type Schemas = components["schemas"];

export type StripHtmlStep = Schemas["StripHtmlStep"];
export type ChunkStep = Schemas["ChunkStep"];
export type PiiScrubStep = Schemas["PiiScrubStep"];
export type DedupeNearStep = Schemas["DedupeNearStep"];
export type DatasetStep = StripHtmlStep | ChunkStep | PiiScrubStep | DedupeNearStep;
type StepName = DatasetStep["step"];
export type Recogniser = Schemas["RecogniserInfo"];
export type PiiAction = NonNullable<PiiScrubStep["actions"]>[string];
export type AppliedStep = Schemas["AppliedStepInfo"];

export type Steps = { steps: DatasetStep[]; recognisers: Recogniser[] };

export const NO_STEPS: Steps = { steps: [], recognisers: [] };

const STEP_ORDER: StepName[] = ["strip_html", "chunk", "pii_scrub", "dedupe_near"];

export const STEP_TITLES: Record<StepName, string> = {
    strip_html: "Strip HTML",
    chunk: "Chunk long inputs",
    pii_scrub: "Scrub personal data",
    dedupe_near: "Remove near duplicates",
};

export const CHUNK_DEFAULTS = { size: 2000, overlap: 200 };
export const NEAR_DEFAULT = 0.9;

export const BUILT_IN_KINDS: { key: string; label: string; names?: boolean }[] = [
    { key: "PERSON", label: "Names", names: true },
    { key: "LOCATION", label: "Places", names: true },
    { key: "EMAIL_ADDRESS", label: "Email addresses" },
    { key: "PHONE_NUMBER", label: "Phone numbers" },
    { key: "CREDIT_CARD", label: "Card numbers" },
    { key: "IBAN_CODE", label: "IBANs" },
    { key: "STREET_ADDRESS", label: "Street addresses" },
    { key: "POSTCODE", label: "Postcodes" },
];

export const ACTIONS: { value: PiiAction; label: string }[] = [
    { value: "keep", label: "Keep" },
    { value: "mask", label: "Mask" },
    { value: "fake", label: "Replace with a fake" },
    { value: "drop", label: "Drop the row" },
];

const ACTION_WORDS: Record<PiiAction, string> = {
    keep: "keep",
    mask: "mask",
    fake: "fake",
    drop: "drop rows",
};

export function patternKey(name: string): string {
    return name.trim().toUpperCase().split(/\s+/).filter(Boolean).join("_");
}

export function cleanSteps(value: Steps): Steps {
    const kinds = new Set([
        ...BUILT_IN_KINDS.map((item) => item.key),
        ...value.recognisers.map((item) => patternKey(item.name)),
    ]);
    const steps = value.steps.map((step) =>
        step.step === "pii_scrub"
            ? {
                  ...step,
                  actions: Object.fromEntries(
                      Object.entries(step.actions ?? {}).filter(([kind]) => kinds.has(kind)),
                  ),
              }
            : step,
    );
    return { steps, recognisers: value.recognisers };
}

export function stepsOf(source: { steps?: DatasetStep[]; recognisers?: Recogniser[] }): Steps {
    return { steps: source.steps ?? [], recognisers: source.recognisers ?? [] };
}

export function findStep<N extends StepName>(
    steps: DatasetStep[],
    name: N,
): Extract<DatasetStep, { step: N }> | undefined {
    return steps.find((item) => item.step === name) as
        | Extract<DatasetStep, { step: N }>
        | undefined;
}

export function withStep(steps: DatasetStep[], step: DatasetStep): DatasetStep[] {
    const others = steps.filter((item) => item.step !== step.step);
    return [...others, step].sort(
        (left, right) => STEP_ORDER.indexOf(left.step) - STEP_ORDER.indexOf(right.step),
    );
}

export function withoutStep(steps: DatasetStep[], name: StepName): DatasetStep[] {
    return steps.filter((item) => item.step !== name);
}

function normal(step: DatasetStep): DatasetStep {
    if (step.step === "chunk") {
        return {
            step: "chunk",
            size: step.size ?? CHUNK_DEFAULTS.size,
            overlap: step.overlap ?? CHUNK_DEFAULTS.overlap,
        };
    }
    if (step.step === "dedupe_near") {
        return { step: "dedupe_near", threshold: step.threshold ?? NEAR_DEFAULT };
    }
    if (step.step === "pii_scrub") {
        const actions = Object.entries(step.actions ?? {}).sort(([left], [right]) =>
            left.localeCompare(right),
        );
        return { step: "pii_scrub", actions: Object.fromEntries(actions) };
    }
    return step;
}

export function sameSteps(left: Steps, right: Steps): boolean {
    const key = (value: Steps) =>
        JSON.stringify([
            value.steps.map(normal),
            value.recognisers.map((item) => [item.name, item.pattern]),
        ]);
    return key(left) === key(right);
}

export function kindLabel(kind: string, recognisers: Recogniser[] = []): string {
    const known = BUILT_IN_KINDS.find((item) => item.key === kind);
    if (known) {
        return known.label;
    }
    return recognisers.find((item) => item.name === kind)?.name ?? kind;
}

function shownKind(kind: string, recognisers: Recogniser[]): string {
    const label = kindLabel(kind, recognisers);
    return BUILT_IN_KINDS.some((item) => item.key === kind) ? label.toLowerCase() : label;
}

export function stepSummary(step: DatasetStep, recognisers: Recogniser[] = []): string {
    if (step.step === "chunk") {
        const { size, overlap } = normal(step) as ChunkStep;
        return `Chunk inputs over ${count(size ?? 0)} characters, ${count(overlap ?? 0)} overlap`;
    }
    if (step.step === "dedupe_near") {
        const threshold = (normal(step) as DedupeNearStep).threshold ?? NEAR_DEFAULT;
        return `Remove near duplicates, ${Math.round(threshold * 100)}% alike or more`;
    }
    if (step.step === "pii_scrub") {
        const acted = Object.entries(step.actions ?? {}).filter(([, action]) => action !== "keep");
        if (acted.length === 0) {
            return "Scrub personal data: keep everything";
        }
        const parts = acted.map(
            ([kind, action]) => `${shownKind(kind, recognisers)} ${ACTION_WORDS[action]}`,
        );
        return `Scrub personal data: ${parts.join(", ")}`;
    }
    return STEP_TITLES[step.step];
}

export function namedSteps(names: StepName[]): string {
    return names.map((name) => STEP_TITLES[name]).join(", ");
}
