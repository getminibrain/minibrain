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
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { useRef, useState } from "react";
import { FormGroup, FormRow } from "~/components/FormRows";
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

export const NOT_A_GUARANTEE =
    "Detection reduces risk and is not a guarantee: it can miss personal data or flag text that is not. Who can open the dataset stays the real control.";

function ActionSelect({
    label,
    value,
    disabled,
    onChange,
}: {
    label: string;
    value: PiiAction;
    disabled: boolean;
    onChange: (value: PiiAction) => void;
}) {
    return (
        <Select
            value={value}
            disabled={disabled}
            onValueChange={(next) => next && onChange(next as PiiAction)}
        >
            <SelectTrigger aria-label={label} className="w-full max-w-56">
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

export function StepsSheet({
    open,
    onOpenChange,
    value,
    namesModel,
    onChange,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    value: Steps;
    namesModel: string | null | undefined;
    onChange: (value: Steps) => void;
}) {
    const { steps, recognisers } = value;
    const setSteps = (next: Steps["steps"]) => onChange({ ...value, steps: next });
    const chunk = findStep(steps, "chunk");
    const scrub = findStep(steps, "pii_scrub");
    const near = findStep(steps, "dedupe_near");
    const actions = scrub?.actions ?? {};
    const setAction = (kind: string, action: PiiAction) =>
        setSteps(withStep(steps, { step: "pii_scrub", actions: { ...actions, [kind]: action } }));
    const patternNames = recognisers.map((item) => patternKey(item.name)).filter(Boolean);
    const problem = patternsProblem(recognisers);
    return (
        <Sheet open={open} onOpenChange={onOpenChange}>
            <SheetContent side="right" className="sm:max-w-xl">
                <SheetHeader>
                    <SheetTitle>Built-in steps</SheetTitle>
                    <SheetDescription>
                        They run on the query's rows in this order when a version is saved. The
                        Transcripts tab shows what they do to the first rows.
                    </SheetDescription>
                </SheetHeader>
                <div className="flex flex-col gap-10">
                    <FormGroup title="Text">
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
                            <span className="text-sm text-muted-foreground">Tags and entities</span>
                        </FormRow>
                        <FormRow
                            id="step-chunk"
                            label="Chunk long inputs"
                            tip="Splits an input longer than the size into pieces, at a paragraph, line, sentence or word where it can. Each piece keeps the row's answer."
                            check={{
                                checked: Boolean(chunk),
                                onCheckedChange: (on) =>
                                    setSteps(
                                        on
                                            ? withStep(steps, { step: "chunk", ...CHUNK_DEFAULTS })
                                            : withoutStep(steps, "chunk"),
                                    ),
                            }}
                        >
                            <NumberField
                                aria-label="Most characters in a piece"
                                value={chunk?.size ?? CHUNK_DEFAULTS.size}
                                min={200}
                                max={100_000}
                                step={100}
                                unit="chars"
                                format={WHOLE}
                                disabled={!chunk}
                                onValueChange={(next) =>
                                    next !== null &&
                                    setSteps(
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
                                disabled={!chunk}
                                onValueChange={(next) =>
                                    next !== null &&
                                    setSteps(
                                        withStep(steps, {
                                            step: "chunk",
                                            size: chunk?.size ?? CHUNK_DEFAULTS.size,
                                            overlap: next,
                                        }),
                                    )
                                }
                                groupClassName="w-36"
                            />
                        </FormRow>
                    </FormGroup>
                    <FormGroup title="Personal data">
                        <FormRow
                            id="step-pii-scrub"
                            label="Scrub personal data"
                            tip="Acts on each kind it finds in every message and answer. A fake is consistent: the same value always becomes the same fake, so the model does not learn placeholder tags."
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
                            <span className="text-sm text-muted-foreground">
                                {namesModel
                                    ? `Names and places with Presidio (${namesModel}), the rest by pattern`
                                    : "By pattern; names and places need Presidio"}
                            </span>
                        </FormRow>
                        {BUILT_IN_KINDS.map((kind) => (
                            <FormRow
                                key={kind.key}
                                label={kind.label}
                                detail={kind.names && !namesModel ? "Not looked for" : undefined}
                            >
                                <ActionSelect
                                    label={kind.label}
                                    value={actions[kind.key] ?? "keep"}
                                    disabled={!scrub || Boolean(kind.names && !namesModel)}
                                    onChange={(action) => setAction(kind.key, action)}
                                />
                            </FormRow>
                        ))}
                        {patternNames.map((name) => (
                            <FormRow key={`kind-${name}`} label={name}>
                                <ActionSelect
                                    label={name}
                                    value={actions[name] ?? "keep"}
                                    disabled={!scrub}
                                    onChange={(action) => setAction(name, action)}
                                />
                            </FormRow>
                        ))}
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
                        {problem && (
                            <p className="text-sm text-destructive sm:col-span-2">{problem}</p>
                        )}
                        <p className="text-sm text-muted-foreground sm:col-span-2">
                            {NOT_A_GUARANTEE}
                        </p>
                    </FormGroup>
                    <FormGroup title="Duplicates">
                        <FormRow
                            id="step-dedupe-near"
                            label="Remove near duplicates"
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
                    </FormGroup>
                </div>
            </SheetContent>
        </Sheet>
    );
}
