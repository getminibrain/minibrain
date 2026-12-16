import type { components } from "~/api/schema";
import type { TrainingMethod } from "~/lib/modelLinks";

type Schemas = components["schemas"];

export type PlanInfo = Schemas["TrainingPlanInfo"];
export type OptionInfo = Schemas["TrainingOptionInfo"];
export type MachinePlan = Schemas["MachinePlanInfo"];
export type LiveModels = Schemas["LiveModelsInfo"];

export type Auto<T> = T | "auto";
export type Strategy = "lora" | "qlora" | "full";
export type Scheduler = "cosine" | "linear" | "constant";

export type Recipe = {
    rank: number;
    alpha: Auto<number>;
    learningRate: number;
    warmup: number;
    scheduler: Scheduler;
    dropout: number;
    weightDecay: number;
    generalShare: number;
    epochs: number;
    maxRows: number | "all";
    microBatch: Auto<number>;
    gradAccum: Auto<number>;
    seqLen: Auto<number>;
    strategy: Auto<Strategy>;
    checkpointing: Auto<boolean>;
    evalEvery: Auto<number>;
    seed: number;
    machine: Auto<string>;
};

export type Quality = "fast" | "balanced" | "quality";
export type Level = Quality | "custom";

export const QUALITIES: { id: Quality; label: string }[] = [
    { id: "fast", label: "Fast" },
    { id: "balanced", label: "Balanced" },
    { id: "quality", label: "Best" },
];

export const MAX_RANK = 64;
export const MIN_HELD_OUT = 50;
const WARMUP = 0.05;
export const MAX_WARMUP = 0.5;
const DROPOUT = 0.05;
export const MAX_DROPOUT = 0.3;
export const MAX_WEIGHT_DECAY = 0.2;
const GENERAL_SHARE = 0.1;
export const MAX_GENERAL_SHARE = 0.5;
export const SCHEDULERS: { value: Scheduler; label: string }[] = [
    { value: "cosine", label: "Cosine" },
    { value: "linear", label: "Linear" },
    { value: "constant", label: "Constant" },
];
export const LEARNING_RATES = [1e-6, 2e-6, 5e-6, 1e-5, 2e-5, 5e-5, 1e-4, 2e-4, 3e-4, 5e-4, 1e-3];
export const GENERATION_CHOICES = [2, 4, 8, 16];
export const DEFAULT_GENERATIONS = 4;
export const MICRO_CHOICES = [1, 2, 4, 8];
export const ACCUM_CHOICES = [1, 2, 4, 8, 16, 32];

const SHARED: Omit<Recipe, "rank" | "learningRate" | "epochs"> = {
    maxRows: "all",
    alpha: "auto",
    microBatch: "auto",
    gradAccum: "auto",
    seqLen: "auto",
    strategy: "auto",
    checkpointing: "auto",
    evalEvery: "auto",
    warmup: WARMUP,
    scheduler: "cosine",
    dropout: DROPOUT,
    weightDecay: 0,
    generalShare: GENERAL_SHARE,
    seed: 7,
    machine: "auto",
};

const METHOD_PRESETS: Record<TrainingMethod, Record<Quality, Recipe>> = {
    sft: {
        fast: { ...SHARED, rank: 8, learningRate: 2e-4, epochs: 1 },
        balanced: { ...SHARED, rank: 16, learningRate: 2e-4, epochs: 2 },
        quality: { ...SHARED, rank: 32, learningRate: 1e-4, epochs: 3 },
    },
    full: {
        fast: { ...SHARED, rank: 16, learningRate: 2e-5, epochs: 1 },
        balanced: { ...SHARED, rank: 16, learningRate: 1e-5, epochs: 2 },
        quality: { ...SHARED, rank: 16, learningRate: 1e-5, epochs: 3 },
    },
    dpo: {
        fast: { ...SHARED, rank: 8, learningRate: 1e-5, epochs: 1 },
        balanced: { ...SHARED, rank: 16, learningRate: 5e-6, epochs: 1 },
        quality: { ...SHARED, rank: 32, learningRate: 5e-6, epochs: 2 },
    },
    grpo: {
        fast: { ...SHARED, rank: 8, learningRate: 1e-5, epochs: 1 },
        balanced: { ...SHARED, rank: 16, learningRate: 1e-5, epochs: 1 },
        quality: { ...SHARED, rank: 32, learningRate: 5e-6, epochs: 2 },
    },
};

const PRESETS = METHOD_PRESETS.sft;

export function presetRecipe(quality: Quality, method: TrainingMethod = "sft"): Recipe {
    return METHOD_PRESETS[method][quality];
}

function qualityOf(recipe: Recipe, method: TrainingMethod = "sft"): Quality | null {
    const keys = Object.keys(recipe) as (keyof Recipe)[];
    const presets = METHOD_PRESETS[method];
    return (
        QUALITIES.find((item) => keys.every((key) => presets[item.id][key] === recipe[key]))?.id ??
        null
    );
}

export function changedFrom(
    recipe: Recipe,
    quality: Quality,
    method: TrainingMethod = "sft",
): number {
    const preset = METHOD_PRESETS[method][quality];
    return (Object.keys(recipe) as (keyof Recipe)[]).filter((key) => preset[key] !== recipe[key])
        .length;
}

export function presetText(quality: Quality, method: TrainingMethod = "sft"): string {
    const preset = METHOD_PRESETS[method][quality];
    const epochs = `${preset.epochs} ${preset.epochs === 1 ? "epoch" : "epochs"}`;
    return method === "full"
        ? `rate ${rateText(preset.learningRate)} · ${epochs}`
        : `rank ${preset.rank} · ${epochs}`;
}

export function labelOf(quality: Quality): string {
    return QUALITIES.find((item) => item.id === quality)?.label ?? quality;
}

function auto<T>(value: Auto<T>): T | undefined {
    return value === "auto" ? undefined : value;
}

export type PlanQuery = {
    method?: TrainingMethod;
    start_version?: number;
    generations?: number;
    rank: number;
    alpha?: number;
    learning_rate: number;
    warmup: number;
    scheduler: Scheduler;
    dropout: number;
    weight_decay: number;
    general_share?: number;
    epochs: number;
    max_rows: number;
    micro_batch?: number;
    grad_accum?: number;
    seq_len?: number;
    strategy?: Strategy;
    checkpointing?: boolean;
    eval_every?: number;
    seed: number;
    machine?: string;
    pool?: string;
    dataset_version_id?: number;
};

export type MethodChoice = {
    method: TrainingMethod;
    startVersion: number | null;
    generations: number;
};

const SFT_CHOICE: MethodChoice = {
    method: "sft",
    startVersion: null,
    generations: DEFAULT_GENERATIONS,
};

export function mixesGeneral(method: TrainingMethod): boolean {
    return method === "sft" || method === "full";
}

export function planQuery(
    recipe: Recipe,
    available: number,
    pool: string | null,
    datasetVersion: number | null,
    choice: MethodChoice = SFT_CHOICE,
): PlanQuery {
    const query: PlanQuery = {
        method: choice.method === "sft" ? undefined : choice.method,
        start_version: choice.startVersion ?? undefined,
        generations: choice.method === "grpo" ? choice.generations : undefined,
        rank: recipe.rank,
        alpha: auto(recipe.alpha),
        learning_rate: recipe.learningRate,
        warmup: recipe.warmup,
        scheduler: recipe.scheduler,
        dropout: recipe.dropout,
        weight_decay: recipe.weightDecay,
        general_share: mixesGeneral(choice.method) ? recipe.generalShare : undefined,
        epochs: recipe.epochs,
        max_rows: Math.max(10, recipe.maxRows === "all" ? available : recipe.maxRows),
        micro_batch: auto(recipe.microBatch),
        grad_accum: auto(recipe.gradAccum),
        seq_len: auto(recipe.seqLen),
        strategy: choice.method === "full" ? undefined : auto(recipe.strategy),
        checkpointing: auto(recipe.checkpointing),
        eval_every: auto(recipe.evalEvery),
        seed: recipe.seed,
        machine: auto(recipe.machine),
        pool: pool ?? undefined,
        dataset_version_id: datasetVersion ?? undefined,
    };
    return Object.fromEntries(
        Object.entries(query).filter(([, value]) => value !== undefined),
    ) as PlanQuery;
}

export type Issue = { field: keyof Recipe | "compute" | "method"; text: string };

export function issuesOf(
    recipe: Recipe,
    plan: PlanInfo | undefined,
    error: string | null,
): Issue[] {
    const found: Issue[] = [];
    if (recipe.rank > MAX_RANK) {
        found.push({
            field: "rank",
            text: `Rank ${recipe.rank} is above ${MAX_RANK}, the largest the serving engines load.`,
        });
    }
    if (recipe.seqLen !== "auto" && plan?.context && recipe.seqLen > plan.context) {
        found.push({
            field: "seqLen",
            text: `The base reads at most ${plan.context.toLocaleString()} tokens.`,
        });
    }
    if (error) {
        found.push({ field: "compute", text: error });
    } else if (plan?.level === "insufficient") {
        found.push({ field: "compute", text: plan.basis });
    }
    return found;
}

export function duration(minutes: number | null | undefined): string {
    if (minutes === null || minutes === undefined) {
        return "–";
    }
    if (minutes < 1) {
        return "under a minute";
    }
    if (minutes < 60) {
        return `${Math.round(minutes)} min`;
    }
    const hours = Math.floor(minutes / 60);
    const rest = Math.round(minutes - hours * 60);
    return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`;
}

export function gigabytes(bytes: number | null | undefined): string {
    if (bytes === null || bytes === undefined) {
        return "–";
    }
    const amount = bytes / 1024 ** 3;
    return amount >= 10 ? `${Math.round(amount)} GB` : `${amount.toFixed(1)} GB`;
}

export function rateText(value: number): string {
    return value.toExponential(0);
}

export function strategyName(strategy: string | null | undefined): string {
    if (strategy === "full") {
        return "Full weights";
    }
    return strategy === "qlora" ? "QLoRA" : "LoRA";
}

export type Start = { basis: Quality; recipe: Recipe; custom: boolean };

const BALANCED_START: Start = { basis: "balanced", recipe: PRESETS.balanced, custom: false };

function nearestRate(value: number): number {
    return LEARNING_RATES.reduce((best, item) =>
        Math.abs(Math.log(item / value)) < Math.abs(Math.log(best / value)) ? item : best,
    );
}

function storedShare(value: unknown, max: number, fallback: number): number {
    return typeof value === "number" && value >= 0 && value <= max ? value : fallback;
}

function storedScheduler(value: unknown): Scheduler {
    return SCHEDULERS.find((item) => item.value === value)?.value ?? "cosine";
}

function positive(value: unknown): number | null {
    const found = Number(value);
    return Number.isFinite(found) && found > 0 ? found : null;
}

export function startFrom(
    stored: Record<string, unknown> | null | undefined,
    method: TrainingMethod = "sft",
): Start {
    const presets = METHOD_PRESETS[method];
    const storedMethod = typeof stored?.method === "string" ? stored.method : "sft";
    const rank = positive(stored?.rank);
    const epochs = positive(stored?.epochs);
    const learningRate = positive(stored?.learning_rate);
    if (rank === null || epochs === null || learningRate === null || storedMethod !== method) {
        return method === "sft"
            ? BALANCED_START
            : { basis: "balanced", recipe: presets.balanced, custom: false };
    }
    const recipe: Recipe = {
        ...presets.balanced,
        rank: Math.round(rank),
        epochs: Math.max(1, Math.round(epochs)),
        learningRate: nearestRate(learningRate),
        warmup: storedShare(stored?.warmup, MAX_WARMUP, WARMUP),
        scheduler: storedScheduler(stored?.scheduler),
        dropout: storedShare(stored?.dropout, MAX_DROPOUT, DROPOUT),
        weightDecay: storedShare(stored?.weight_decay, MAX_WEIGHT_DECAY, 0),
        generalShare: storedShare(stored?.general_share, MAX_GENERAL_SHARE, GENERAL_SHARE),
    };
    const matched = qualityOf(recipe, method);
    return matched
        ? { basis: matched, recipe: presets[matched], custom: false }
        : { basis: "balanced", recipe, custom: true };
}

export type RunValues = {
    rank: number | null;
    epochs: number | null;
    learningRate: number | null;
    maxRows: number | null;
    available: number | null;
    overrides: string[];
    method?: TrainingMethod;
};

export type SettingChange = { key: string; before: number | null; after: number | null };

const PRESET_KEYS = ["rank", "epochs", "learning_rate"] as const;
type PresetKey = (typeof PRESET_KEYS)[number];
const PRESET_OWNED = new Set<string>([...PRESET_KEYS, "max_rows"]);

function presetValue(quality: Quality, key: PresetKey, method: TrainingMethod = "sft"): number {
    const preset = METHOD_PRESETS[method][quality];
    if (key === "rank") {
        return preset.rank;
    }
    return key === "epochs" ? preset.epochs : preset.learningRate;
}

function runValue(run: RunValues, key: PresetKey): number | null {
    if (key === "rank") {
        return run.rank;
    }
    return key === "epochs" ? run.epochs : run.learningRate;
}

function sameNumber(left: number, right: number): boolean {
    return Math.abs(left - right) <= 1e-9 * Math.max(Math.abs(left), Math.abs(right));
}

export function recordedRun(run: RunValues): boolean {
    return PRESET_KEYS.some((key) => runValue(run, key) !== null);
}

function runPreset(run: RunValues): Quality {
    const matched = QUALITIES.find((item) =>
        PRESET_KEYS.every((key) => {
            const value = runValue(run, key);
            return value !== null && sameNumber(value, presetValue(item.id, key, run.method));
        }),
    );
    return matched?.id ?? "balanced";
}

export function cappedRows(maxRows: number | null, available: number | null): number | null {
    if (maxRows === null || available === null || maxRows >= available) {
        return null;
    }
    return maxRows;
}

export function presetChanges(run: RunValues): { basis: Quality; changes: SettingChange[] } {
    const basis = runPreset(run);
    const changes: SettingChange[] = PRESET_KEYS.flatMap((key) => {
        const after = runValue(run, key);
        const before = presetValue(basis, key, run.method);
        return after === null || sameNumber(after, before) ? [] : [{ key, before, after }];
    });
    const capped = cappedRows(run.maxRows, run.available);
    if (capped !== null) {
        changes.push({ key: "max_rows", before: null, after: capped });
    }
    const others = run.overrides
        .filter((name) => !PRESET_OWNED.has(name))
        .map((key) => ({ key, before: null, after: null }));
    return { basis, changes: [...changes, ...others] };
}

export function hoursText(minutes: number): string {
    const hours = minutes / 60;
    return hours < 0.1 ? "< 0.1" : `≈ ${hours.toFixed(1)}`;
}
