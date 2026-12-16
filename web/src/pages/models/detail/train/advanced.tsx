import {
    InfoTip,
    Label,
    NumberField,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import { FORM_GROUP_GAP, FORM_ROW_GAP } from "~/components/FormRows";
import { count } from "~/lib/format";
import type { TrainingMethod } from "~/lib/modelLinks";
import {
    ACCUM_CHOICES,
    type Auto,
    type Issue,
    LEARNING_RATES,
    MAX_DROPOUT,
    MAX_GENERAL_SHARE,
    MAX_RANK,
    MAX_WARMUP,
    MAX_WEIGHT_DECAY,
    MICRO_CHOICES,
    type MachinePlan,
    type PlanInfo,
    type Recipe,
    SCHEDULERS,
    type Scheduler,
    type Strategy,
    mixesGeneral,
    rateText,
    strategyName,
} from "./recipe";

type Change = (patch: Partial<Recipe>) => void;

const WHOLE = { maximumFractionDigits: 0 };
const FRACTION = { maximumFractionDigits: 3 };
const PERCENT = { style: "percent", maximumFractionDigits: 1 } as const;
const WARMUP_TIP =
    "Steps at the start where the learning rate ramps up from 0 to its set value, so early, noisy updates stay small. 0% turns it off.";
const SCHEDULER_TIP =
    "How the learning rate changes after warmup: cosine eases it down to near 0, linear lowers it in a straight line, constant keeps it fixed.";
const DROPOUT_TIP =
    "Randomly drops part of the adapter's input during training so it can't lean on single features; higher helps against overfitting on small datasets.";
const WEIGHT_DECAY_TIP =
    "Pulls the adapter's weights slightly toward zero each step; a small value such as 0.01 can reduce overfitting.";

const GENERAL_TIP =
    "Share of the rows trained on that come from minibrain's bundled general instruction set (general-chat v1, everyday questions and answers from OpenAssistant), so the model keeps answering in plain chat. It is never scored. 0% turns it off.";

function generalDetail(share: number, plan: PlanInfo | undefined): string | undefined {
    if (share === 0) {
        return "Off";
    }
    return plan ? `≈ ${count(plan.general_rows ?? 0)} general rows` : undefined;
}

function warmupDetail(warmup: number, plan: PlanInfo | undefined): string | undefined {
    if (warmup === 0) {
        return "Off";
    }
    if (plan?.steps == null || plan.warmup_steps == null) {
        return undefined;
    }
    return `≈ ${count(plan.warmup_steps)} of ${count(plan.steps)} steps`;
}

function evalTip(checks: number | null, rows: number, heldOut: number): string {
    const measured =
        rows < heldOut
            ? `the first ${count(rows)} of ${count(heldOut)} held-out rows`
            : `${count(heldOut)} held-out rows`;
    const when =
        checks === null
            ? `Automatic measures held-out loss on ${measured} a few times during the run and at the end.`
            : `${count(checks)} ${checks === 1 ? "check" : "checks"} of held-out loss on ${measured}, the last at the end. Each costs a little time.`;
    return rows < heldOut ? `${when} The final score uses every held-out row.` : when;
}

function Warn({ children }: { children: ReactNode }) {
    return <span className="text-warning">{children}</span>;
}

function Group({ id, label, children }: { id: string; label: string; children: ReactNode }) {
    return (
        <section aria-labelledby={id} className="flex flex-col gap-4">
            <h4 id={id} className="text-sm text-muted-foreground">
                {label}
            </h4>
            <div className={cn("flex flex-col", FORM_ROW_GAP)}>{children}</div>
        </section>
    );
}

function Field({
    id,
    label,
    detail,
    error,
    children,
}: {
    id: string;
    label: ReactNode;
    detail?: ReactNode;
    error?: string;
    children: ReactNode;
}) {
    return (
        <div className="flex flex-col gap-1">
            <div className="grid gap-label @sm:grid-cols-[minmax(0,1fr)_10.5rem] @sm:items-center @sm:gap-3">
                <div className="flex min-w-0 flex-col">
                    <Label htmlFor={id} className="font-normal">
                        {label}
                    </Label>
                    {detail && (
                        <span className="truncate text-sm text-muted-foreground tabular-nums">
                            {detail}
                        </span>
                    )}
                </div>
                <div className="min-w-0">{children}</div>
            </div>
            {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
    );
}

function Tipped({ label, tip }: { label: string; tip: ReactNode }) {
    return (
        <span className="inline-flex items-center gap-1.5">
            {label}
            <InfoTip label={label}>{tip}</InfoTip>
        </span>
    );
}

function errorFor(issues: Issue[], field: keyof Recipe): string | undefined {
    return issues.find((issue) => issue.field === field)?.text;
}

function ChoiceSelect<T extends string | number | boolean>({
    id,
    value,
    choices,
    onChange,
    disabled,
}: {
    id: string;
    value: Auto<T>;
    choices: { value: Auto<T>; label: string }[];
    onChange: (value: Auto<T>) => void;
    disabled: boolean;
}) {
    const key = (item: Auto<T>) => String(item);
    return (
        <Select
            disabled={disabled}
            value={key(value)}
            onValueChange={(next) => {
                const found = choices.find((item) => key(item.value) === next);
                if (found) {
                    onChange(found.value);
                }
            }}
        >
            <SelectTrigger id={id} className="w-full">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {choices.map((item) => (
                    <SelectItem key={key(item.value)} value={key(item.value)} label={item.label}>
                        <span className="tabular-nums">{item.label}</span>
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export function Advanced({
    recipe,
    onChange,
    plan,
    available,
    heldOut,
    issues,
    next,
    machines,
    disabled,
    method = "sft",
}: {
    method?: TrainingMethod;
    disabled: boolean;
    machines: MachinePlan[];
    recipe: Recipe;
    onChange: Change;
    plan: PlanInfo | undefined;
    available: number;
    heldOut: number;
    issues: Issue[];
    next: number;
}) {
    const chosen = plan?.chosen;
    const machine = plan?.machine ?? "the machine";
    const alpha = recipe.alpha === "auto" ? recipe.rank * 2 : recipe.alpha;
    const rows = recipe.maxRows === "all" ? available : recipe.maxRows;
    const longest = plan?.longest_tokens ?? 0;
    const seq = plan?.seq_len ?? (recipe.seqLen === "auto" ? longest : recipe.seqLen);
    const steps = plan?.steps ?? 0;
    const evalEvery = recipe.evalEvery === "auto" ? null : recipe.evalEvery;
    const lossRows = plan?.loss_rows ?? heldOut;
    const checks = evalEvery ? Math.floor(Math.max(steps - 1, 0) / evalEvery) + 1 : null;
    const adapter = method !== "full";
    return (
        <div className="@container">
            <div className={cn("grid @xl:grid-cols-2", FORM_GROUP_GAP)}>
                <div className={cn("flex flex-col", FORM_GROUP_GAP)}>
                    {adapter && (
                        <Group id="train-group-adapter" label="Adapter">
                            <Field
                                id="train-rank"
                                label={
                                    <Tipped
                                        label="Rank"
                                        tip={`Capacity of the adapter: higher learns more and needs more memory. Serving loads up to ${MAX_RANK}.`}
                                    />
                                }
                                error={errorFor(issues, "rank")}
                            >
                                <NumberField
                                    disabled={disabled}
                                    className="w-full"
                                    groupClassName="w-full"
                                    id="train-rank"
                                    value={recipe.rank}
                                    onValueChange={(value) =>
                                        onChange({ rank: value ?? recipe.rank })
                                    }
                                    min={1}
                                    max={MAX_RANK}
                                    step={1}
                                    largeStep={8}
                                    format={WHOLE}
                                />
                            </Field>
                            <Field
                                id="train-alpha"
                                label={
                                    <Tipped
                                        label="Alpha"
                                        tip={
                                            recipe.alpha === "auto"
                                                ? `Scales the adapter's updates; follows 2 × rank (${recipe.rank * 2}).`
                                                : `Scales the adapter's updates; 2 × rank (${recipe.rank * 2}) is usual.`
                                        }
                                    />
                                }
                            >
                                <NumberField
                                    disabled={disabled}
                                    className="w-full"
                                    groupClassName="w-full"
                                    id="train-alpha"
                                    value={alpha}
                                    onValueChange={(value) =>
                                        onChange({
                                            alpha:
                                                value === null || value === recipe.rank * 2
                                                    ? "auto"
                                                    : value,
                                        })
                                    }
                                    min={1}
                                    max={512}
                                    step={1}
                                    largeStep={8}
                                    format={WHOLE}
                                />
                            </Field>
                            <Field
                                id="train-dropout"
                                label={<Tipped label="Dropout" tip={DROPOUT_TIP} />}
                            >
                                <NumberField
                                    disabled={disabled}
                                    className="w-full"
                                    groupClassName="w-full"
                                    id="train-dropout"
                                    value={recipe.dropout}
                                    onValueChange={(value) =>
                                        onChange({ dropout: value ?? recipe.dropout })
                                    }
                                    min={0}
                                    max={MAX_DROPOUT}
                                    step={0.01}
                                    largeStep={0.05}
                                    format={FRACTION}
                                />
                            </Field>
                        </Group>
                    )}
                    <Group id="train-group-optimisation" label="Optimisation">
                        <Field
                            id="train-rate"
                            label={
                                <Tipped
                                    label="Learning rate"
                                    tip={
                                        recipe.learningRate >= 1e-3 ? (
                                            <Warn>
                                                Often diverges with LoRA; 2e-4 is the usual start.
                                            </Warn>
                                        ) : (
                                            "Step size of each update. Lower is steadier and slower to learn."
                                        )
                                    }
                                />
                            }
                        >
                            <ChoiceSelect<number>
                                disabled={disabled}
                                id="train-rate"
                                value={recipe.learningRate}
                                choices={LEARNING_RATES.map((value) => ({
                                    value,
                                    label: rateText(value),
                                }))}
                                onChange={(value) =>
                                    onChange({ learningRate: value === "auto" ? 2e-4 : value })
                                }
                            />
                        </Field>
                        <Field
                            id="train-warmup"
                            label={<Tipped label="Warmup" tip={WARMUP_TIP} />}
                            detail={warmupDetail(recipe.warmup, plan)}
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-warmup"
                                value={recipe.warmup}
                                onValueChange={(value) =>
                                    onChange({ warmup: value ?? recipe.warmup })
                                }
                                min={0}
                                max={MAX_WARMUP}
                                step={0.01}
                                largeStep={0.05}
                                format={PERCENT}
                            />
                        </Field>
                        <Field
                            id="train-scheduler"
                            label={<Tipped label="Schedule" tip={SCHEDULER_TIP} />}
                        >
                            <ChoiceSelect<Scheduler>
                                disabled={disabled}
                                id="train-scheduler"
                                value={recipe.scheduler}
                                choices={SCHEDULERS}
                                onChange={(value) =>
                                    onChange({ scheduler: value === "auto" ? "cosine" : value })
                                }
                            />
                        </Field>
                        <Field
                            id="train-weight-decay"
                            label={<Tipped label="Weight decay" tip={WEIGHT_DECAY_TIP} />}
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-weight-decay"
                                value={recipe.weightDecay}
                                onValueChange={(value) =>
                                    onChange({ weightDecay: value ?? recipe.weightDecay })
                                }
                                min={0}
                                max={MAX_WEIGHT_DECAY}
                                step={0.01}
                                largeStep={0.05}
                                format={FRACTION}
                            />
                        </Field>
                        <Field
                            id="train-epochs"
                            label={
                                <Tipped
                                    label="Epochs"
                                    tip={
                                        recipe.epochs >= 5 ? (
                                            <Warn>
                                                Past 4 passes the model starts to memorise its rows.
                                            </Warn>
                                        ) : (
                                            "Passes over the rows. More fits your data closer."
                                        )
                                    }
                                />
                            }
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-epochs"
                                value={recipe.epochs}
                                onValueChange={(value) =>
                                    onChange({ epochs: value ?? recipe.epochs })
                                }
                                min={1}
                                max={10}
                                step={1}
                                format={WHOLE}
                            />
                        </Field>
                        <Field
                            id="train-rows"
                            label={
                                <Tipped
                                    label="Max rows"
                                    tip={
                                        rows >= available ? (
                                            `Uses all ${count(available)} training rows.`
                                        ) : rows < 200 ? (
                                            <Warn>{`Only ${count(rows)} of ${count(available)} rows: fine for a smoke test, weak for a release.`}</Warn>
                                        ) : (
                                            `Uses ${count(rows)} of ${count(available)} rows.`
                                        )
                                    }
                                />
                            }
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-rows"
                                value={recipe.maxRows === "all" ? null : rows}
                                placeholder="All"
                                onValueChange={(value) =>
                                    onChange({
                                        maxRows:
                                            value === null || value >= available ? "all" : value,
                                    })
                                }
                                min={10}
                                max={Math.max(available, 10)}
                                step={100}
                                largeStep={1000}
                                format={WHOLE}
                            />
                        </Field>
                        {mixesGeneral(method) && (
                            <Field
                                id="train-general"
                                label={<Tipped label="General mix" tip={GENERAL_TIP} />}
                                detail={generalDetail(recipe.generalShare, plan)}
                            >
                                <NumberField
                                    disabled={disabled}
                                    className="w-full"
                                    groupClassName="w-full"
                                    id="train-general"
                                    value={recipe.generalShare}
                                    onValueChange={(value) =>
                                        onChange({ generalShare: value ?? recipe.generalShare })
                                    }
                                    min={0}
                                    max={MAX_GENERAL_SHARE}
                                    step={0.05}
                                    largeStep={0.1}
                                    format={PERCENT}
                                />
                            </Field>
                        )}
                        <Field
                            id="train-micro"
                            label={
                                <Tipped
                                    label="Batch"
                                    tip={`Rows per forward pass. Automatic picks ${chosen ? chosen.micro_batch : "the largest that fits"}${chosen ? ` on ${machine}` : ""}.`}
                                />
                            }
                        >
                            <ChoiceSelect<number>
                                disabled={disabled}
                                id="train-micro"
                                value={recipe.microBatch}
                                choices={[
                                    {
                                        value: "auto",
                                        label: chosen
                                            ? `Automatic (${chosen.micro_batch})`
                                            : "Automatic",
                                    },
                                    ...MICRO_CHOICES.map((value) => ({
                                        value,
                                        label: String(value),
                                    })),
                                ]}
                                onChange={(value) => onChange({ microBatch: value })}
                            />
                        </Field>
                        <Field
                            id="train-accum"
                            label={
                                <Tipped
                                    label="Accumulation"
                                    tip={
                                        chosen && plan?.grad_accum
                                            ? `Gradient accumulation: batches per update, ${chosen.micro_batch} × ${plan.grad_accum} = ${chosen.micro_batch * plan.grad_accum} rows per step, ${count(steps)} steps.`
                                            : "Gradient accumulation: batches per update."
                                    }
                                />
                            }
                        >
                            <ChoiceSelect<number>
                                disabled={disabled}
                                id="train-accum"
                                value={recipe.gradAccum}
                                choices={[
                                    {
                                        value: "auto",
                                        label: chosen
                                            ? `Automatic (${chosen.grad_accum})`
                                            : "Automatic",
                                    },
                                    ...ACCUM_CHOICES.map((value) => ({
                                        value,
                                        label: String(value),
                                    })),
                                ]}
                                onChange={(value) => onChange({ gradAccum: value })}
                            />
                        </Field>
                    </Group>
                </div>
                <div className={cn("flex flex-col", FORM_GROUP_GAP)}>
                    <Group id="train-group-sequence" label="Sequence">
                        <Field
                            id="train-seq"
                            label={
                                <Tipped
                                    label="Length"
                                    tip={
                                        recipe.seqLen !== "auto" && recipe.seqLen < longest ? (
                                            <Warn>{`Longest example: about ${count(longest)} tokens; longer rows get cut.`}</Warn>
                                        ) : (
                                            `Longest example: about ${count(longest)} tokens. ${recipe.seqLen === "auto" ? "Automatic fits it." : "Longer rows get cut."}`
                                        )
                                    }
                                />
                            }
                            error={errorFor(issues, "seqLen")}
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-seq"
                                value={seq > 0 ? seq : null}
                                placeholder="Automatic"
                                onValueChange={(value) => onChange({ seqLen: value ?? "auto" })}
                                min={32}
                                max={131072}
                                step={16}
                                largeStep={256}
                                format={WHOLE}
                                unit="tokens"
                            />
                        </Field>
                    </Group>
                    <Group id="train-group-memory" label="Memory">
                        <Field
                            id="train-machine"
                            label={
                                <Tipped
                                    label="Machine"
                                    tip="Plans batch and memory for one machine in the pool. Any plans for the best machine there."
                                />
                            }
                        >
                            <ChoiceSelect<string>
                                disabled={disabled}
                                id="train-machine"
                                value={recipe.machine}
                                choices={[
                                    { value: "auto", label: "Any" },
                                    ...machines.map((item) => ({
                                        value: item.name,
                                        label: item.name,
                                    })),
                                ]}
                                onChange={(value) => onChange({ machine: value })}
                            />
                        </Field>
                        {adapter && (
                            <Field
                                id="train-strategy"
                                label={
                                    <Tipped
                                        label="LoRA type"
                                        tip="QLoRA holds the base in 4 bits: about a third of the memory, a little slower."
                                    />
                                }
                            >
                                <ChoiceSelect<Strategy>
                                    disabled={disabled}
                                    id="train-strategy"
                                    value={recipe.strategy}
                                    choices={[
                                        {
                                            value: "auto",
                                            label: chosen
                                                ? `Automatic (${strategyName(chosen.strategy)})`
                                                : "Automatic",
                                        },
                                        { value: "lora", label: "LoRA" },
                                        { value: "qlora", label: "QLoRA" },
                                    ]}
                                    onChange={(value) => onChange({ strategy: value })}
                                />
                            </Field>
                        )}
                        <Field
                            id="train-checkpointing"
                            label={
                                <Tipped
                                    label="Checkpointing"
                                    tip="Gradient checkpointing recomputes activations instead of storing them: less memory, about 25% slower."
                                />
                            }
                        >
                            <ChoiceSelect<boolean>
                                disabled={disabled}
                                id="train-checkpointing"
                                value={recipe.checkpointing}
                                choices={[
                                    {
                                        value: "auto",
                                        label: chosen
                                            ? `Automatic (${chosen.checkpointing ? "on" : "off"})`
                                            : "Automatic",
                                    },
                                    { value: true, label: "On" },
                                    { value: false, label: "Off" },
                                ]}
                                onChange={(value) => onChange({ checkpointing: value })}
                            />
                        </Field>
                    </Group>
                    <Group id="train-group-evaluation" label="Evaluation">
                        <Field
                            id="train-eval"
                            label={
                                <Tipped
                                    label="Score every"
                                    tip={evalTip(checks, lossRows, heldOut)}
                                />
                            }
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-eval"
                                value={evalEvery}
                                onValueChange={(value) => onChange({ evalEvery: value ?? "auto" })}
                                min={10}
                                max={5000}
                                step={10}
                                largeStep={100}
                                format={WHOLE}
                                placeholder="Auto"
                                unit="steps"
                            />
                        </Field>
                    </Group>
                    <Group id="train-group-seed" label="Reproducibility">
                        <Field
                            id="train-seed"
                            label={
                                <Tipped
                                    label="Seed"
                                    tip={`Same seed, data and settings train the same weights for v${next}.`}
                                />
                            }
                        >
                            <NumberField
                                disabled={disabled}
                                className="w-full"
                                groupClassName="w-full"
                                id="train-seed"
                                value={recipe.seed}
                                onValueChange={(value) => onChange({ seed: value ?? recipe.seed })}
                                min={0}
                                max={2147483647}
                                step={1}
                                format={{ maximumFractionDigits: 0, useGrouping: false }}
                            />
                        </Field>
                    </Group>
                </div>
            </div>
        </div>
    );
}
