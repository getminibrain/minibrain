import { IconPlus, IconTrash } from "@tabler/icons-react";
import {
    Button,
    Input,
    NumberField,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type ReactNode, useRef, useState } from "react";
import { FormHint, FormRow, FormRows } from "~/components/FormRows";
import { Amount, PersonalPatternRow } from "./CleanupGroup";
import type { Cleanup } from "./cleanup";
import {
    ACTIONS,
    BUILT_IN_KINDS,
    CHUNK_DEFAULTS,
    NEAR_DEFAULT,
    type PiiAction,
    type Recogniser,
    type Steps,
    findStep,
    patternKey,
    withStep,
    withoutStep,
} from "./steps";

const WHOLE = { maximumFractionDigits: 0 } as const;

const NOT_A_GUARANTEE =
    "Detection reduces risk and is not a guarantee: it can miss personal data or flag text that is not. Who can open the dataset stays the real control.";

function ActionSelect({
    label,
    value,
    disabled,
    onChange,
}: {
    label: string;
    value: PiiAction;
    disabled?: boolean;
    onChange: (value: PiiAction) => void;
}) {
    return (
        <Select
            value={value}
            disabled={disabled}
            onValueChange={(next) => next && onChange(next as PiiAction)}
        >
            <SelectTrigger aria-label={label} className="w-36">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {ACTIONS.map((action) => (
                    <SelectItem key={action.value} value={action.value}>
                        {action.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function PatternRows({
    recognisers,
    onChange,
}: {
    recognisers: Recogniser[];
    onChange: (recognisers: Recogniser[]) => void;
}) {
    const counter = useRef(0);
    const fresh = () => {
        counter.current += 1;
        return `pattern-${counter.current}`;
    };
    const [ids, setIds] = useState<string[]>(() => recognisers.map(fresh));
    const rowIds =
        ids.length === recognisers.length ? ids : recognisers.map((_, at) => ids[at] ?? fresh());
    const set = (index: number, patch: Partial<Recogniser>) =>
        onChange(recognisers.map((item, at) => (at === index ? { ...item, ...patch } : item)));
    const remove = (index: number) => {
        setIds(rowIds.filter((_, at) => at !== index));
        onChange(recognisers.filter((_, at) => at !== index));
    };
    const add = () => {
        setIds([...rowIds, fresh()]);
        onChange([...recognisers, { name: "", pattern: "" }]);
    };
    return (
        <div className="flex w-full flex-col gap-2">
            {recognisers.map((item, index) => (
                <div key={rowIds[index]} className="flex items-center gap-2">
                    <Input
                        aria-label="Name"
                        value={item.name}
                        placeholder="CUSTOMER_ID"
                        maxLength={40}
                        className="w-36 shrink-0 font-mono"
                        onChange={(event) => set(index, { name: event.target.value })}
                    />
                    <Input
                        aria-label="Regular expression"
                        value={item.pattern}
                        placeholder="CUST-\d{6}"
                        maxLength={500}
                        className="min-w-0 flex-1 font-mono"
                        onChange={(event) => set(index, { pattern: event.target.value })}
                    />
                    <Tooltip>
                        <TooltipTrigger asChild>
                            <Button
                                variant="ghost"
                                size="icon-sm"
                                aria-label={`Remove ${item.name || "pattern"}`}
                                onClick={() => remove(index)}
                            >
                                <IconTrash />
                            </Button>
                        </TooltipTrigger>
                        <TooltipContent>Remove</TooltipContent>
                    </Tooltip>
                </div>
            ))}
            <span>
                <Button
                    variant="outline"
                    size="sm"
                    disabled={recognisers.length >= 20}
                    onClick={add}
                >
                    <IconPlus />
                    Add pattern
                </Button>
            </span>
        </div>
    );
}

export function patternsProblem(recognisers: Recogniser[]): string | null {
    const names = recognisers.map((item) => patternKey(item.name));
    if (recognisers.some((item) => !item.name.trim() || !item.pattern)) {
        return "Give every pattern a name and a regular expression";
    }
    if (names.some((name) => !/^[A-Z][A-Z0-9_]{1,39}$/.test(name))) {
        return "Pattern names take 2 to 40 letters, digits or underscores, starting with a letter";
    }
    if (new Set(names).size !== names.length) {
        return "Two patterns share a name";
    }
    return null;
}

type LongChoice = "keep" | "drop" | "split";

const LONG_CHOICES: { value: LongChoice; label: string }[] = [
    { value: "drop", label: "Drop them" },
    { value: "split", label: "Split into pieces" },
];

function longChoiceOf(steps: Steps["steps"], cleanup: Cleanup | null): LongChoice {
    if (findStep(steps, "chunk")) {
        return "split";
    }
    return cleanup?.max_tokens ? "drop" : "keep";
}

function LongInputsRow({
    steps,
    cleanup,
    maxTokens,
    onSteps,
    onCleanup,
}: {
    steps: Steps["steps"];
    cleanup: Cleanup | null;
    maxTokens: number;
    onSteps: (steps: Steps["steps"]) => void;
    onCleanup: (cleanup: Cleanup) => void;
}) {
    const choice = longChoiceOf(steps, cleanup);
    const chunk = findStep(steps, "chunk");
    const choices = cleanup ? LONG_CHOICES : LONG_CHOICES.filter((item) => item.value !== "drop");
    const choose = (next: LongChoice) => {
        onSteps(
            next === "split"
                ? withStep(steps, { step: "chunk", ...CHUNK_DEFAULTS })
                : withoutStep(steps, "chunk"),
        );
        if (cleanup) {
            onCleanup({ ...cleanup, max_tokens: next === "drop" ? maxTokens : null });
        }
    };
    return (
        <FormRow
            id="step-long"
            label="Long inputs"
            align="start"
            tip="Drop a row whose input runs past a number of tokens, estimated from its length, or split the input into pieces at a paragraph, line, sentence or word, each piece keeping the row's answer."
            check={{
                checked: choice !== "keep",
                onCheckedChange: (on) => choose(on ? (cleanup ? "drop" : "split") : "keep"),
            }}
        >
            <div className="flex flex-wrap items-center gap-2">
                <Select value={choice} onValueChange={(next) => next && choose(next as LongChoice)}>
                    <SelectTrigger aria-label="What to do with long inputs" className="w-44">
                        <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                        {choices.map((item) => (
                            <SelectItem key={item.value} value={item.value}>
                                {item.label}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
                {choice === "drop" && cleanup && (
                    <Amount
                        label="Keep inputs up to this many tokens"
                        value={cleanup.max_tokens ?? maxTokens}
                        min={1}
                        max={1_000_000}
                        unit="tokens"
                        disabled={false}
                        onChange={(value) => onCleanup({ ...cleanup, max_tokens: value })}
                    />
                )}
                {choice === "split" && (
                    <>
                        <NumberField
                            aria-label="Most characters in a piece"
                            value={chunk?.size ?? CHUNK_DEFAULTS.size}
                            min={200}
                            max={100_000}
                            step={100}
                            unit="chars"
                            format={WHOLE}
                            onValueChange={(next) =>
                                next !== null &&
                                onSteps(
                                    withStep(steps, {
                                        step: "chunk",
                                        size: next,
                                        overlap: Math.min(
                                            chunk?.overlap ?? CHUNK_DEFAULTS.overlap,
                                            Math.floor(next / 2),
                                        ),
                                    }),
                                )
                            }
                            groupClassName="w-36"
                        />
                        <NumberField
                            aria-label="Characters a piece repeats from the one before"
                            value={chunk?.overlap ?? CHUNK_DEFAULTS.overlap}
                            min={0}
                            max={Math.floor((chunk?.size ?? CHUNK_DEFAULTS.size) / 2)}
                            step={50}
                            unit="overlap"
                            format={WHOLE}
                            onValueChange={(next) =>
                                next !== null &&
                                onSteps(
                                    withStep(steps, {
                                        step: "chunk",
                                        size: chunk?.size ?? CHUNK_DEFAULTS.size,
                                        overlap: next,
                                    }),
                                )
                            }
                            groupClassName="w-36"
                        />
                    </>
                )}
            </div>
        </FormRow>
    );
}

export function TextSteps({
    value,
    cleanup,
    maxTokens,
    note,
    onChange,
    onCleanup,
}: {
    value: Steps;
    cleanup: Cleanup | null;
    maxTokens: number;
    note: ReactNode;
    onChange: (value: Steps) => void;
    onCleanup: (cleanup: Cleanup) => void;
}) {
    const { steps } = value;
    const setSteps = (next: Steps["steps"]) => onChange({ ...value, steps: next });
    const near = findStep(steps, "dedupe_near");
    return (
        <>
            <FormRows labels="narrow">
                <FormRow
                    id="step-strip-html"
                    label="Strip HTML"
                    tip="Removes tags, scripts and styles and decodes entities in every message. Answers that are JSON stay as they are."
                    check={{
                        checked: Boolean(findStep(steps, "strip_html")),
                        onCheckedChange: (on) =>
                            setSteps(
                                on
                                    ? withStep(steps, { step: "strip_html" })
                                    : withoutStep(steps, "strip_html"),
                            ),
                    }}
                >
                    {null}
                </FormRow>
                <LongInputsRow
                    steps={steps}
                    cleanup={cleanup}
                    maxTokens={maxTokens}
                    onSteps={setSteps}
                    onCleanup={onCleanup}
                />
                <FormRow
                    id="step-dedupe-near"
                    label="Near duplicates"
                    tip="Drops a row whose input shares this much of its text with an earlier one, once case and punctuation are ignored (MinHash over five-character pieces)."
                    check={{
                        checked: Boolean(near),
                        onCheckedChange: (on) =>
                            setSteps(
                                on
                                    ? withStep(steps, {
                                          step: "dedupe_near",
                                          threshold: NEAR_DEFAULT,
                                      })
                                    : withoutStep(steps, "dedupe_near"),
                            ),
                    }}
                >
                    <NumberField
                        aria-label="How alike two inputs are"
                        value={Math.round((near?.threshold ?? NEAR_DEFAULT) * 100)}
                        min={50}
                        max={100}
                        unit="% alike"
                        format={WHOLE}
                        disabled={!near}
                        onValueChange={(next) =>
                            next !== null &&
                            setSteps(
                                withStep(steps, {
                                    step: "dedupe_near",
                                    threshold: next / 100,
                                }),
                            )
                        }
                        groupClassName="w-40"
                    />
                </FormRow>
            </FormRows>
            {note && <FormHint>{note}</FormHint>}
        </>
    );
}

export function PersonalSteps({
    value,
    cleanup,
    namesModel,
    note,
    onChange,
    onCleanup,
}: {
    value: Steps;
    cleanup: Cleanup | null;
    namesModel: string | null | undefined;
    note: ReactNode;
    onChange: (value: Steps) => void;
    onCleanup: (cleanup: Cleanup) => void;
}) {
    const { steps, recognisers } = value;
    const setSteps = (next: Steps["steps"]) => onChange({ ...value, steps: next });
    const scrub = findStep(steps, "pii_scrub");
    const actions = scrub?.actions ?? {};
    const setAction = (kind: string, action: PiiAction) =>
        setSteps(withStep(steps, { step: "pii_scrub", actions: { ...actions, [kind]: action } }));
    const patternNames = recognisers.map((item) => patternKey(item.name)).filter(Boolean);
    const problem = patternsProblem(recognisers);
    return (
        <>
            <FormRows labels="narrow">
                {cleanup && <PersonalPatternRow cleanup={cleanup} onChange={onCleanup} />}
                <FormRow
                    id="step-pii-scrub"
                    label="Scrub"
                    tip={`Acts on each kind it finds in every message and answer when a version is saved; a fake is the same for the same value. ${namesModel ? `Names and places with Presidio (${namesModel}), the rest by pattern.` : "Names and places need a names model (Settings, Data)."} ${NOT_A_GUARANTEE}`}
                    check={{
                        checked: Boolean(scrub),
                        onCheckedChange: (on) =>
                            setSteps(
                                on
                                    ? withStep(steps, { step: "pii_scrub", actions })
                                    : withoutStep(steps, "pii_scrub"),
                            ),
                    }}
                >
                    {scrub && (
                        <ul className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 pl-6">
                            {BUILT_IN_KINDS.map((kind) => (
                                <li key={kind.key} className="contents">
                                    <span className="truncate">{kind.label}</span>
                                    {kind.names && !namesModel ? (
                                        <Tooltip>
                                            <TooltipTrigger asChild>
                                                <span className="justify-self-end text-sm text-muted-foreground">
                                                    Off
                                                </span>
                                            </TooltipTrigger>
                                            <TooltipContent>
                                                Needs a names model, under Settings, Data
                                            </TooltipContent>
                                        </Tooltip>
                                    ) : (
                                        <ActionSelect
                                            label={kind.label}
                                            value={actions[kind.key] ?? "keep"}
                                            onChange={(action) => setAction(kind.key, action)}
                                        />
                                    )}
                                </li>
                            ))}
                            {patternNames.map((name) => (
                                <li key={`kind-${name}`} className="contents">
                                    <span className="truncate font-mono text-sm">{name}</span>
                                    <ActionSelect
                                        label={name}
                                        value={actions[name] ?? "keep"}
                                        onChange={(action) => setAction(name, action)}
                                    />
                                </li>
                            ))}
                        </ul>
                    )}
                </FormRow>
                <FormRow
                    label="Your patterns"
                    align="start"
                    tip="Regular expressions for internal IDs, such as customer numbers or employee IDs. The checks count them as personal data, and the scrub can act on them."
                >
                    <PatternRows
                        recognisers={recognisers}
                        onChange={(next) => onChange({ ...value, recognisers: next })}
                    />
                </FormRow>
            </FormRows>
            {problem && <p className="text-sm text-destructive">{problem}</p>}
            {note && <FormHint>{note}</FormHint>}
        </>
    );
}
