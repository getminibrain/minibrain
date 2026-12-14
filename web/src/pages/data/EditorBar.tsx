import {
    IconArrowRight,
    IconArrowsRight,
    IconChevronDown,
    IconDatabase,
    IconInfoCircle,
    IconList,
    IconMessages,
    IconPlus,
    IconUpload,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import {
    Button,
    Checkbox,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuGroup,
    DropdownMenuLabel,
    DropdownMenuRadioGroup,
    DropdownMenuRadioItem,
    DropdownMenuTrigger,
    InfoTip,
    Popover,
    PopoverContent,
    PopoverTrigger,
    RadioGroup,
    RadioGroupItem,
    SearchInput,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    type StepState,
    Stepper,
    StepperItem,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useId, useState } from "react";
import type { SourceSummary } from "~/api/client";
import { useSourcesStats } from "~/api/queries";
import { StackedForms } from "~/components/FormRows";
import { count } from "~/lib/format";
import { DATA_PATH } from "./catalogue";
import { type ColumnFacts, columnFacts } from "./columnFacts";
import { type Draft, chosenSources, withColumnRole } from "./draft";
import { SourceIcon } from "./icons";
import { type ColumnMapping, type MappingTurns, type Shape, shapeOf, withShape } from "./mapping";
import type { StepTone } from "./recipeSummary";
import { sharedColumns } from "./sql";

const PANEL = "flex max-h-[min(40rem,75vh)] flex-col overflow-hidden p-0";

function PanelHead({ title, sub }: { title: ReactNode; sub?: ReactNode }) {
    return (
        <div className="flex shrink-0 flex-col gap-0.5 px-4 pt-3 pb-2">
            <p className="font-semibold">{title}</p>
            {sub && <p className="text-sm text-muted-foreground">{sub}</p>}
        </div>
    );
}

function BarTip({ tip, children }: { tip: string; children: ReactNode }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>{children}</TooltipTrigger>
            <TooltipContent>{tip}</TooltipContent>
        </Tooltip>
    );
}

function sourceLabel(chosen: SourceSummary[]): string {
    if (chosen.length === 0) {
        return "Pick a source";
    }
    return chosen.length === 1 ? chosen[0].name : `${chosen[0].name} +${chosen.length - 1}`;
}

function SourceLine({ source }: { source: SourceSummary }) {
    return (
        <>
            <SourceIcon source={source} className="size-4 shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate">{source.name}</span>
            {source.rows !== null && (
                <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                    {count(source.rows)}
                </span>
            )}
        </>
    );
}

const ROW = "flex h-9 items-center gap-2 rounded-md px-2";
const ROW_BUTTON = cn(
    ROW,
    "min-w-0 flex-1 text-left outline-none hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring",
);

export function SourceMenu({
    draft,
    sources,
    onPick,
}: {
    draft: Draft;
    sources: SourceSummary[];
    onPick: (ids: string[]) => void;
}) {
    const [open, setOpen] = useState(false);
    const [query, setQuery] = useState("");
    const chosen = chosenSources(draft, sources);
    const needle = query.trim().toLowerCase();
    const others = sources.filter(
        (item) =>
            !draft.sources.includes(String(item.id)) &&
            `${item.name} ${item.table}`.toLowerCase().includes(needle),
    );
    const use = (ids: string[]) => {
        onPick(ids);
        setOpen(false);
    };
    const first = chosen[0];
    return (
        <Popover
            open={open}
            onOpenChange={(next) => {
                setOpen(next);
                setQuery("");
            }}
        >
            <PopoverTrigger asChild>
                <Button
                    variant="outline"
                    aria-label={`Source: ${sourceLabel(chosen)}`}
                    className="max-w-64"
                >
                    {first && <SourceIcon source={first} />}
                    <span className="truncate">{sourceLabel(chosen)}</span>
                    <IconChevronDown />
                </Button>
            </PopoverTrigger>
            <PopoverContent align="start" className={cn(PANEL, "w-[26rem]")}>
                <PanelHead
                    title="Rows come from"
                    sub="Pick a source. Combine sources that share column names."
                />
                <div className="px-3 pb-2">
                    <SearchInput
                        value={query}
                        onValueChange={setQuery}
                        placeholder="Find a source"
                        aria-label="Find a source"
                    />
                </div>
                <div className="flex min-h-0 flex-col overflow-y-auto">
                    {chosen.length > 0 && (
                        <div className="border-t px-2 py-1.5">
                            <p className="px-2 py-1 text-sm text-muted-foreground">In use</p>
                            <ul className="flex flex-col">
                                {chosen.map((item) => (
                                    <li key={item.id} className={cn(ROW, "bg-accent/40")}>
                                        <SourceLine source={item} />
                                        {chosen.length > 1 && (
                                            <Button
                                                variant="ghost"
                                                size="icon-xs"
                                                aria-label={`Stop using ${item.name}`}
                                                onClick={() =>
                                                    use(
                                                        draft.sources.filter(
                                                            (id) => id !== String(item.id),
                                                        ),
                                                    )
                                                }
                                            >
                                                <IconX />
                                            </Button>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )}
                    <div className="border-t px-2 py-1.5">
                        {others.length === 0 ? (
                            <p className="px-2 py-1 text-sm text-muted-foreground">
                                {needle ? "No source matches." : "No other sources."}
                            </p>
                        ) : (
                            <ul className="flex flex-col">
                                {others.map((item) => (
                                    <li key={item.id} className="group flex items-center gap-1">
                                        <button
                                            type="button"
                                            className={ROW_BUTTON}
                                            onClick={() => use([String(item.id)])}
                                        >
                                            <SourceLine source={item} />
                                        </button>
                                        {chosen.length > 0 && (
                                            <BarTip tip="Combine with the sources in use">
                                                <Button
                                                    variant="ghost"
                                                    size="icon-sm"
                                                    aria-label={`Combine with ${item.name}`}
                                                    onClick={() =>
                                                        use([...draft.sources, String(item.id)])
                                                    }
                                                >
                                                    <IconPlus />
                                                </Button>
                                            </BarTip>
                                        )}
                                    </li>
                                ))}
                            </ul>
                        )}
                    </div>
                </div>
            </PopoverContent>
        </Popover>
    );
}

const SHAPES: { key: Shape; label: string; icon: TablerIcon; text: string }[] = [
    {
        key: "pair",
        label: "Pairs",
        icon: IconArrowsRight,
        text: "Each row is one example: an input and its answer, such as a ticket and its label.",
    },
    {
        key: "chat",
        label: "Chats",
        icon: IconMessages,
        text: "Each row holds a whole conversation in one column, in OpenAI's chat format. The last assistant message is the answer.",
    },
    {
        key: "turns",
        label: "Messages",
        icon: IconList,
        text: "Each row is one message. Rows with the same conversation id become one chat, in time order.",
    },
];

export function ShapeMenu({ shape, onShape }: { shape: Shape; onShape: (shape: Shape) => void }) {
    const current = SHAPES.find((item) => item.key === shape) ?? SHAPES[0];
    const Icon = current.icon;
    return (
        <DropdownMenu>
            <BarTip tip="What each row is">
                <DropdownMenuTrigger asChild>
                    <Button variant="outline" aria-label={`What each row is: ${current.label}`}>
                        <Icon />
                        {current.label}
                        <IconChevronDown />
                    </Button>
                </DropdownMenuTrigger>
            </BarTip>
            <DropdownMenuContent align="start" className="w-96">
                <DropdownMenuGroup>
                    <DropdownMenuLabel>What each row is</DropdownMenuLabel>
                    <DropdownMenuRadioGroup
                        value={shape}
                        onValueChange={(next) => onShape(next as Shape)}
                    >
                        {SHAPES.map((item) => (
                            <DropdownMenuRadioItem
                                key={item.key}
                                value={item.key}
                                className="items-start py-2"
                            >
                                <span className="flex min-w-0 flex-col gap-0.5">
                                    <span className="font-medium">{item.label}</span>
                                    <span className="text-sm whitespace-normal text-muted-foreground">
                                        {item.text}
                                    </span>
                                </span>
                            </DropdownMenuRadioItem>
                        ))}
                    </DropdownMenuRadioGroup>
                </DropdownMenuGroup>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

type PickGroup = {
    label?: string;
    columns: ColumnFacts[];
    checked: (column: string) => boolean;
    note?: (facts: ColumnFacts) => string | null;
    onToggle: (column: string, on: boolean) => void;
};

function ColumnText({ facts }: { facts: ColumnFacts }) {
    return (
        <>
            <code className="shrink-0 font-mono font-semibold">{facts.name}</code>
            <span className="shrink-0 font-mono text-sm text-muted-foreground">
                {facts.type.toLowerCase()}
            </span>
            <span className="min-w-0 truncate text-sm text-muted-foreground">
                {facts.samples[0] ?? ""}
            </span>
        </>
    );
}

function Note({ text }: { text: string | null }) {
    return text ? (
        <span className="shrink-0 rounded-md bg-accent px-1.5 text-sm text-accent-foreground">
            {text}
        </span>
    ) : null;
}

function CheckRow({ facts, group }: { facts: ColumnFacts; group: PickGroup }) {
    const id = useId();
    return (
        <li className={cn(ROW, "gap-2.5 hover:bg-secondary")}>
            <Checkbox
                id={id}
                checked={group.checked(facts.name)}
                onCheckedChange={(on) => group.onToggle(facts.name, on === true)}
            />
            <label htmlFor={id} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                <ColumnText facts={facts} />
            </label>
            <Note text={group.note?.(facts) ?? null} />
        </li>
    );
}

function RadioRow({ facts, note }: { facts: ColumnFacts; note: string | null }) {
    const id = useId();
    return (
        <li className={cn(ROW, "gap-2.5 hover:bg-secondary")}>
            <RadioGroupItem id={id} value={facts.name} />
            <label htmlFor={id} className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                <ColumnText facts={facts} />
            </label>
            <Note text={note} />
        </li>
    );
}

function matching(columns: ColumnFacts[], needle: string): ColumnFacts[] {
    return columns.filter((facts) => facts.name.toLowerCase().includes(needle));
}

function ColumnButton({
    name,
    label,
    tip,
    title,
    sub,
    foot,
    children,
}: {
    name: string;
    label: string | null;
    tip: string;
    title: string;
    sub: string;
    foot?: ReactNode;
    children: (needle: string) => ReactNode;
}) {
    const [query, setQuery] = useState("");
    return (
        <Popover onOpenChange={() => setQuery("")}>
            <BarTip tip={tip}>
                <PopoverTrigger asChild>
                    <Button
                        variant="outline"
                        aria-label={`${name}: ${label ?? "none"}`}
                        className={cn("max-w-64", !label && "text-warning")}
                    >
                        <span className={cn("truncate", label && "font-mono font-semibold")}>
                            {label ?? `Pick ${name.toLowerCase()}`}
                        </span>
                        <IconChevronDown />
                    </Button>
                </PopoverTrigger>
            </BarTip>
            <PopoverContent align="start" className={cn(PANEL, "w-[28rem]")}>
                <PanelHead title={title} sub={sub} />
                <div className="px-3 pb-2">
                    <SearchInput
                        value={query}
                        onValueChange={setQuery}
                        placeholder="Find a column"
                        aria-label="Find a column"
                    />
                </div>
                <div className="flex min-h-0 flex-col overflow-y-auto">
                    {children(query.trim().toLowerCase())}
                </div>
                {foot && (
                    <p className="shrink-0 border-t px-4 py-2.5 text-sm text-muted-foreground">
                        {foot}
                    </p>
                )}
            </PopoverContent>
        </Popover>
    );
}

function Section({ label, children }: { label?: string; children: ReactNode }) {
    return (
        <div className="border-t px-2 py-1.5">
            {label && <p className="px-2 py-1 text-sm text-muted-foreground">{label}</p>}
            {children}
        </div>
    );
}

function CheckList({ group, needle }: { group: PickGroup; needle: string }) {
    const shown = matching(group.columns, needle);
    return shown.length === 0 ? null : (
        <Section label={group.label}>
            <ul className="flex flex-col">
                {shown.map((facts) => (
                    <CheckRow key={facts.name} facts={facts} group={group} />
                ))}
            </ul>
        </Section>
    );
}

function joinedLabel(columns: string[]): string | null {
    if (columns.length === 0) {
        return null;
    }
    return columns.length === 1 ? columns[0] : `${columns[0]} +${columns.length - 1}`;
}

function valuesNote(facts: ColumnFacts): string | null {
    if (facts.distinct === null || facts.distinct > 50) {
        return null;
    }
    return `${count(facts.distinct)} ${facts.distinct === 1 ? "value" : "values"}`;
}

function PairPickers({
    draft,
    sources,
    facts,
    onChange,
}: {
    draft: Draft;
    sources: SourceSummary[];
    facts: ColumnFacts[];
    onChange: (draft: Draft) => void;
}) {
    const mapping = draft.mapping;
    const setRole = (role: "input" | "context" | "answer") => (column: string, on: boolean) =>
        onChange(withColumnRole(draft, sources, column, on ? role : null));
    const notAnswer = facts.filter((item) => !mapping.answers.includes(item.name));
    const inputs = notAnswer.filter((item) => !mapping.context.includes(item.name));
    const contexts = notAnswer.filter((item) => !mapping.inputs.includes(item.name));
    const answers = facts.filter(
        (item) => !mapping.inputs.includes(item.name) && !mapping.context.includes(item.name),
    );
    const inputLabel = joinedLabel(mapping.inputs);
    const contextNote = mapping.context.length > 0 ? ` + ${mapping.context.length} context` : "";
    return (
        <>
            <ColumnButton
                name="Input"
                label={inputLabel && `${inputLabel}${contextNote}`}
                tip="Input: what the model is given"
                title="Input: what the model is given"
                sub="Tick one or more. Several are read one after the other, a line each."
                foot="The answer columns are left out of this list."
            >
                {(needle) => (
                    <>
                        <CheckList
                            needle={needle}
                            group={{
                                label: "Input",
                                columns: inputs,
                                checked: (column) => mapping.inputs.includes(column),
                                onToggle: setRole("input"),
                            }}
                        />
                        <CheckList
                            needle={needle}
                            group={{
                                label: "As context · placed under the input as numbered sources",
                                columns: contexts,
                                checked: (column) => mapping.context.includes(column),
                                onToggle: setRole("context"),
                            }}
                        />
                    </>
                )}
            </ColumnButton>
            <IconArrowRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            <ColumnButton
                name="Answer"
                label={joinedLabel(mapping.answers)}
                tip="Answer: what the model should reply"
                title="Answer: what the model should reply"
                sub="One column is a plain answer. Several become one JSON answer with a field each."
                foot="Answers that repeat a few values make a classifier."
            >
                {(needle) => (
                    <CheckList
                        needle={needle}
                        group={{
                            columns: answers,
                            checked: (column) => mapping.answers.includes(column),
                            note: valuesNote,
                            onToggle: setRole("answer"),
                        }}
                    />
                )}
            </ColumnButton>
        </>
    );
}

function RadioList({
    facts,
    value,
    needle,
    note,
    onChange,
}: {
    facts: ColumnFacts[];
    value: string;
    needle: string;
    note?: (facts: ColumnFacts) => string | null;
    onChange: (column: string) => void;
}) {
    const shown = matching(facts, needle);
    return (
        <Section>
            {shown.length === 0 ? (
                <p className="px-2 py-1 text-sm text-muted-foreground">No column matches.</p>
            ) : (
                <RadioGroup
                    value={value}
                    onValueChange={(next) => onChange(String(next))}
                    className="flex flex-col gap-0"
                >
                    <ul className="flex flex-col">
                        {shown.map((item) => (
                            <RadioRow key={item.name} facts={item} note={note?.(item) ?? null} />
                        ))}
                    </ul>
                </RadioGroup>
            )}
        </Section>
    );
}

function ChatPicker({
    mapping,
    facts,
    onChange,
}: {
    mapping: ColumnMapping;
    facts: ColumnFacts[];
    onChange: (mapping: ColumnMapping) => void;
}) {
    return (
        <>
            <ColumnButton
                name="Conversation"
                label={mapping.messages || null}
                tip="The column that holds each conversation"
                title="Conversation"
                sub="The column of user and assistant messages, in OpenAI's chat format."
            >
                {(needle) => (
                    <RadioList
                        facts={facts}
                        value={mapping.messages ?? ""}
                        needle={needle}
                        onChange={(messages) => onChange({ ...mapping, messages })}
                    />
                )}
            </ColumnButton>
            <span className="flex shrink-0 items-center gap-1.5 text-sm text-muted-foreground">
                <IconInfoCircle aria-hidden="true" className="size-4" />
                The last assistant message is the answer
            </span>
        </>
    );
}

const TURN_FIELDS: { key: keyof MappingTurns & string; name: string; sub: string }[] = [
    {
        key: "conversation",
        name: "Conversation",
        sub: "Rows with the same value are one conversation.",
    },
    { key: "role", name: "Role", sub: "The column that says who wrote each message." },
    { key: "content", name: "Text", sub: "The text of each message." },
    { key: "order", name: "Order", sub: "Puts the messages of a conversation in order." },
];

type Speaker = "user" | "assistant" | "none";

const SPEAKERS: { key: Speaker; label: string }[] = [
    { key: "user", label: "User" },
    { key: "assistant", label: "Assistant" },
    { key: "none", label: "Left out" },
];

function speakerOf(turns: MappingTurns, value: string): Speaker {
    if (value === turns.user) {
        return "user";
    }
    return value === turns.assistant ? "assistant" : "none";
}

function spoken(turns: MappingTurns, value: string, speaker: Speaker): MappingTurns {
    const cleared = {
        ...turns,
        user: turns.user === value ? "" : turns.user,
        assistant: turns.assistant === value ? "" : turns.assistant,
    };
    return speaker === "none" ? cleared : { ...cleared, [speaker]: value };
}

function RoleValues({
    turns,
    values,
    onChange,
}: {
    turns: MappingTurns;
    values: string[];
    onChange: (turns: MappingTurns) => void;
}) {
    const shown = [...new Set([turns.user, turns.assistant, ...values].filter(Boolean))];
    if (shown.length === 0) {
        return null;
    }
    return (
        <Section label="Which values mean what">
            <ul className="flex flex-col gap-1 px-2 pb-1">
                {shown.map((value) => (
                    <li key={value} className="flex h-9 items-center gap-2">
                        <code className="min-w-0 flex-1 truncate font-mono">{value}</code>
                        <IconArrowRight
                            aria-hidden="true"
                            className="size-4 shrink-0 text-muted-foreground"
                        />
                        <Select
                            value={speakerOf(turns, value)}
                            onValueChange={(next) =>
                                next && onChange(spoken(turns, value, next as Speaker))
                            }
                        >
                            <SelectTrigger aria-label={`${value} is`} className="w-36">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                                {SPEAKERS.map((item) => (
                                    <SelectItem key={item.key} value={item.key}>
                                        {item.label}
                                    </SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                    </li>
                ))}
            </ul>
        </Section>
    );
}

function TurnPickers({
    mapping,
    facts,
    onChange,
}: {
    mapping: ColumnMapping;
    facts: ColumnFacts[];
    onChange: (mapping: ColumnMapping) => void;
}) {
    const turns = mapping.turns;
    if (!turns) {
        return null;
    }
    const setTurns = (next: MappingTurns) => onChange({ ...mapping, turns: next });
    const values = facts.find((item) => item.name === turns.role)?.samples ?? [];
    return (
        <>
            {TURN_FIELDS.map((field) => (
                <ColumnButton
                    key={field.key}
                    name={field.name}
                    label={turns[field.key] || null}
                    tip={`${field.name}: ${field.sub.toLowerCase()}`}
                    title={field.name}
                    sub={field.sub}
                >
                    {(needle) => (
                        <>
                            <RadioList
                                facts={facts}
                                value={turns[field.key]}
                                needle={needle}
                                onChange={(column) => setTurns({ ...turns, [field.key]: column })}
                            />
                            {field.key === "role" && (
                                <RoleValues turns={turns} values={values} onChange={setTurns} />
                            )}
                        </>
                    )}
                </ColumnButton>
            ))}
        </>
    );
}

export function AutoControls({
    draft,
    sources,
    onPick,
    onChange,
}: {
    draft: Draft;
    sources: SourceSummary[];
    onPick: (ids: string[]) => void;
    onChange: (draft: Draft) => void;
}) {
    const chosen = chosenSources(draft, sources);
    const columns = sharedColumns(chosen);
    const stats = useSourcesStats(chosen.map((item) => item.id)).map((item) => item.data);
    const facts = columnFacts(chosen, stats, columns);
    const shape = shapeOf(draft.mapping);
    const setMapping = (mapping: ColumnMapping) => onChange({ ...draft, mapping });
    const mappable = chosen.length > 0 && columns.length > 0;
    return (
        <>
            <SourceMenu draft={draft} sources={sources} onPick={onPick} />
            {mappable && (
                <>
                    <ShapeMenu
                        shape={shape}
                        onShape={(next) => setMapping(withShape(draft.mapping, next, columns))}
                    />
                    {shape === "pair" && (
                        <PairPickers
                            draft={draft}
                            sources={sources}
                            facts={facts}
                            onChange={onChange}
                        />
                    )}
                    {shape === "chat" && (
                        <ChatPicker mapping={draft.mapping} facts={facts} onChange={setMapping} />
                    )}
                    {shape === "turns" && (
                        <TurnPickers mapping={draft.mapping} facts={facts} onChange={setMapping} />
                    )}
                </>
            )}
        </>
    );
}

export type EditorStep = {
    key: string;
    title: string;
    about: string;
    summary: string;
    tone?: StepTone;
    active: boolean;
    body: ReactNode;
};

function stepState(step: EditorStep): StepState {
    if (step.tone === "destructive") {
        return "error";
    }
    if (step.tone === "warning") {
        return "warning";
    }
    return step.active ? "on" : "off";
}

export function StepsPanel({ steps }: { steps: EditorStep[] }) {
    return (
        <div className="px-4 py-5">
            <Stepper>
                {steps.map((step, index) => (
                    <StepperItem
                        key={step.key}
                        index={index + 1}
                        title={
                            <span className="inline-flex items-center gap-1.5">
                                {step.title}
                                <InfoTip label={`About ${step.title.toLowerCase()}`}>
                                    {step.about}
                                </InfoTip>
                            </span>
                        }
                        state={stepState(step)}
                    >
                        <StackedForms>{step.body}</StackedForms>
                    </StepperItem>
                ))}
            </Stepper>
        </div>
    );
}

const FIRST_SOURCES = 6;
const LIST_HEIGHT = `calc(${FIRST_SOURCES} * 2.75rem + ${FIRST_SOURCES + 1}px)`;

export function PickFirstSource({
    sources,
    onPick,
}: {
    sources: SourceSummary[];
    onPick: (ids: string[]) => void;
}) {
    const [query, setQuery] = useState("");
    const needle = query.trim().toLowerCase();
    const shown = sources
        .filter((item) => `${item.name} ${item.table}`.toLowerCase().includes(needle))
        .slice(0, FIRST_SOURCES);
    const many = sources.length > FIRST_SOURCES;
    return (
        <div className="grid min-h-0 flex-1 place-items-center overflow-y-auto p-6">
            <div className="flex w-full max-w-sm flex-col items-center gap-4">
                <span className="flex size-12 items-center justify-center rounded-xl border bg-card text-primary">
                    <IconDatabase className="size-6" />
                </span>
                <p className="text-lg font-semibold">
                    {sources.length > 0 ? "Pick a source" : "No sources yet"}
                </p>
                {many && (
                    <div className="w-full">
                        <SearchInput
                            value={query}
                            onValueChange={setQuery}
                            placeholder="Find a source"
                            aria-label="Find a source"
                        />
                    </div>
                )}
                {sources.length > 0 ? (
                    <div className="w-full" style={many ? { minHeight: LIST_HEIGHT } : undefined}>
                        {shown.length === 0 ? (
                            <p className="pt-3 text-center text-sm text-muted-foreground">
                                No source matches.
                            </p>
                        ) : (
                            <ul className="flex w-full flex-col overflow-hidden rounded-lg border bg-card">
                                {shown.map((item) => (
                                    <li key={item.id} className="border-b last:border-b-0">
                                        <button
                                            type="button"
                                            onClick={() => onPick([String(item.id)])}
                                            className="flex h-11 w-full items-center gap-2.5 px-3 text-left outline-none hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
                                        >
                                            <SourceLine source={item} />
                                        </button>
                                    </li>
                                ))}
                            </ul>
                        )}
                    </div>
                ) : (
                    <Button asChild>
                        <a href={DATA_PATH}>
                            <IconUpload />
                            Upload a file
                        </a>
                    </Button>
                )}
            </div>
        </div>
    );
}
