import {
    IconArrowBackUp,
    IconCheck,
    IconCode,
    IconPlus,
    IconSparkles,
    IconX,
} from "@tabler/icons-react";
import {
    Badge,
    Button,
    CheckboxField,
    Input,
    SegmentedTabs,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SqlEditor,
} from "obp-ui";
import type { SourceSummary } from "~/api/client";
import type { MappingSqlInfo } from "~/api/mappingQueries";
import { usePresets, useSourcesStats } from "~/api/queries";
import { FORM_ROW_GAP, FormControl, FormGroup, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { count, errorText } from "~/lib/format";
import { type CleanupDefaults, CleanupGroup } from "./CleanupGroup";
import { type ColumnFacts, columnFacts } from "./columnFacts";
import { typeWord } from "./columnTypes";
import { type Draft, chosenSources, withColumnRole } from "./draft";
import {
    type ColumnMapping,
    type ColumnRole,
    type ConditionList,
    type MappingCondition,
    type MappingReason,
    type MappingTurns,
    OPS,
    type Shape,
    blankCondition,
    listed,
    needsValue,
    proposedColumns,
    roleOf,
    sameProposal,
    shapeOf,
    withShape,
} from "./mapping";
import { sharedColumns } from "./sql";

const NONE = "none";
const BEST_FIT = "best";

const ROLE_TABS = [
    { key: "input", label: "Input", tip: "Text the model reads" },
    { key: "context", label: "Context", tip: "Added below the input as name: value" },
    { key: "answer", label: "Answer", tip: "The answer it should give" },
    { key: NONE, label: "—", tip: "Not used" },
];

const SHAPES = [
    { key: "pair", label: "Input and answer" },
    { key: "chat", label: "Chat column" },
    { key: "turns", label: "One row a turn" },
];

const REASON_ROLES: Record<string, string> = {
    input: "Input",
    context: "Context",
    answer: "Answer",
    messages: "Messages",
    conversation: "Conversation",
    role: "Role",
    content: "Text",
    order: "Order",
    hold_out: "Held out",
};

export type ProposalActions = {
    busy: boolean;
    error: unknown;
    onPropose: (preset: string | null) => void;
    onAccept: () => void;
    onRestore: () => void;
    onDismiss: () => void;
};

function SourceSelect({
    id,
    value,
    placeholder,
    sources,
    onChange,
}: {
    id: string;
    value: string;
    placeholder: string;
    sources: SourceSummary[];
    onChange: (value: string) => void;
}) {
    return (
        <Select value={value} onValueChange={(next) => onChange(String(next ?? ""))}>
            <SelectTrigger id={id} className="w-full">
                <SelectValue placeholder={placeholder} />
            </SelectTrigger>
            <SelectContent>
                {sources.map((item) => (
                    <SelectItem key={item.id} value={String(item.id)} description={item.table}>
                        {item.name}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function AddSource({
    sources,
    onAdd,
}: {
    sources: SourceSummary[];
    onAdd: (id: string) => void;
}) {
    return (
        <Select value="" onValueChange={(next) => next && onAdd(String(next))}>
            <SelectTrigger aria-label="Combine with another source" className="w-auto">
                <span className="inline-flex items-center gap-1.5">
                    <IconPlus className="size-4" />
                    Combine
                </span>
            </SelectTrigger>
            <SelectContent>
                {sources.map((item) => (
                    <SelectItem key={item.id} value={String(item.id)} description={item.table}>
                        {item.name}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function SourcePicker({
    draft,
    sources,
    onPick,
}: {
    draft: Draft;
    sources: SourceSummary[];
    onPick: (ids: string[]) => void;
}) {
    const [first = "", ...rest] = draft.sources;
    const chosen = chosenSources(draft, sources);
    const others = sources.filter((item) => !draft.sources.includes(String(item.id)));
    return (
        <FormRows labels="compact">
            <FormRow id="dataset-source" label="Source">
                <FormControl>
                    <SourceSelect
                        id="dataset-source"
                        value={first}
                        placeholder="Pick a source"
                        sources={sources.filter(
                            (item) => String(item.id) === first || !rest.includes(String(item.id)),
                        )}
                        onChange={(next) => onPick([next, ...rest])}
                    />
                </FormControl>
                {first && others.length > 0 && (
                    <AddSource
                        sources={others}
                        onAdd={(next) => onPick([...draft.sources, next])}
                    />
                )}
            </FormRow>
            {rest.length > 0 && (
                <FormRow label="Plus" align="start">
                    <ul className="flex w-full flex-col">
                        {chosen.slice(1).map((item) => (
                            <li key={item.id} className="flex h-8 min-w-0 items-center gap-2">
                                <span className="truncate">{item.name}</span>
                                <span className="truncate font-mono text-sm text-muted-foreground">
                                    {item.table}
                                </span>
                                <Button
                                    variant="ghost"
                                    size="icon-xs"
                                    aria-label={`Stop combining ${item.name}`}
                                    onClick={() =>
                                        onPick(draft.sources.filter((id) => id !== String(item.id)))
                                    }
                                >
                                    <IconX />
                                </Button>
                            </li>
                        ))}
                    </ul>
                </FormRow>
            )}
        </FormRows>
    );
}

function PresetSelect({
    value,
    found,
    disabled,
    onChange,
}: {
    value: string | null;
    found: string;
    disabled: boolean;
    onChange: (preset: string | null) => void;
}) {
    const presets = usePresets().data?.presets ?? [];
    const label = (key: string) => presets.find((item) => item.key === key)?.label ?? key;
    return (
        <Select
            value={value ?? BEST_FIT}
            disabled={disabled}
            onValueChange={(next) => onChange(next && next !== BEST_FIT ? String(next) : null)}
        >
            <SelectTrigger aria-label="Propose for" size="sm" className="w-52">
                <SelectValue>
                    {value === null ? `Best fit: ${label(found)}` : label(value)}
                </SelectValue>
            </SelectTrigger>
            <SelectContent>
                <SelectItem value={BEST_FIT} description="The preset the data looks like">
                    Best fit
                </SelectItem>
                {presets.map((item) => (
                    <SelectItem key={item.key} value={item.key} description={item.hint}>
                        {item.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function ReasonLine({ reason }: { reason: MappingReason }) {
    return (
        <>
            <dt className="text-muted-foreground">{REASON_ROLES[reason.role] ?? reason.role}</dt>
            <dd className="min-w-0">
                <span className="font-mono">{listed(reason.columns)}</span>
                <span className="text-muted-foreground"> · {reason.text}</span>
            </dd>
        </>
    );
}

function ProposalPanel({
    draft,
    actions,
}: {
    draft: Draft;
    actions: ProposalActions;
}) {
    const proposed = draft.proposed;
    if (!proposed) {
        return (
            <div className="flex flex-col gap-2">
                <div>
                    <Button
                        variant="outline"
                        size="sm"
                        disabled={actions.busy}
                        onClick={() => actions.onPropose(null)}
                    >
                        <IconSparkles />
                        {actions.busy ? "Proposing…" : "Propose columns"}
                    </Button>
                </div>
                <ErrorLine error={actions.error} />
            </div>
        );
    }
    const { found } = proposed;
    const fits = found.mapping !== null && found.mapping !== undefined;
    const changed = fits && !sameProposal(draft.mapping, proposed.mapping);
    return (
        <section
            aria-label="Proposed columns"
            className="flex flex-col gap-2 rounded-lg border px-4 py-3"
        >
            <div className="flex flex-wrap items-center gap-2">
                <IconSparkles className="size-4 text-muted-foreground" />
                <span className="font-medium">Proposed for</span>
                <PresetSelect
                    value={proposed.preset}
                    found={found.preset}
                    disabled={actions.busy}
                    onChange={actions.onPropose}
                />
                <span className="ml-auto flex items-center gap-1">
                    {fits &&
                        (changed ? (
                            <Button variant="outline" size="sm" onClick={actions.onRestore}>
                                <IconArrowBackUp />
                                Use proposal
                            </Button>
                        ) : (
                            <Button size="sm" onClick={actions.onAccept}>
                                <IconCheck />
                                Accept
                            </Button>
                        ))}
                    <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label="Hide the proposal"
                        onClick={actions.onDismiss}
                    >
                        <IconX />
                    </Button>
                </span>
            </div>
            {found.reasons.length > 0 && (
                <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1">
                    {found.reasons.map((reason) => (
                        <ReasonLine
                            key={`${reason.role}:${reason.columns.join()}`}
                            reason={reason}
                        />
                    ))}
                </dl>
            )}
            {(found.note || changed) && (
                <p className="text-sm text-muted-foreground">
                    {found.note ?? "You changed the proposed columns."}
                </p>
            )}
        </section>
    );
}

function RoleLine({
    title,
    hint,
    columns,
    proposed,
    empty,
}: {
    title: string;
    hint: string;
    columns: string[];
    proposed: boolean;
    empty: string;
}) {
    return (
        <>
            <dt className="flex items-baseline gap-2">
                {title}
                <span className="font-mono text-sm text-muted-foreground">{hint}</span>
            </dt>
            <dd className="flex min-w-0 items-center gap-2">
                {columns.length > 0 ? (
                    <span className="truncate font-mono">{columns.join(", ")}</span>
                ) : (
                    <span className="text-muted-foreground">{empty}</span>
                )}
                {proposed && columns.length > 0 && <Badge variant="neutral">proposed</Badge>}
            </dd>
        </>
    );
}

function RoleSummary({ mapping, proposal }: { mapping: ColumnMapping; proposal: Set<string> }) {
    const proposed = (columns: string[]) =>
        columns.length > 0 && columns.every((column) => proposal.has(column));
    return (
        <div className="@container">
            <dl className="grid grid-cols-1 gap-x-6 gap-y-1 @sm:grid-cols-[max-content_minmax(0,1fr)] @sm:items-center @sm:gap-y-2">
                <RoleLine
                    title="Text the model reads"
                    hint="input"
                    columns={mapping.inputs}
                    proposed={proposed(mapping.inputs)}
                    empty="Pick a column below"
                />
                {mapping.context.length > 0 && (
                    <RoleLine
                        title="Context below it"
                        hint="name: value"
                        columns={mapping.context}
                        proposed={proposed(mapping.context)}
                        empty=""
                    />
                )}
                <RoleLine
                    title="Answer it should give"
                    hint={mapping.answers.length > 1 ? "JSON fields" : "label"}
                    columns={mapping.answers}
                    proposed={proposed(mapping.answers)}
                    empty="Pick a column below"
                />
            </dl>
        </div>
    );
}

function distinctNote(distinct: number, combined: boolean): string {
    const about = `About ${count(distinct)} distinct ${distinct === 1 ? "value" : "values"}, estimated from the source's rows`;
    return combined ? `${about}; the most in any one of the combined sources` : about;
}

function ColumnRow({
    facts,
    role,
    combined,
    onRole,
}: {
    facts: ColumnFacts;
    role: string;
    combined: boolean;
    onRole: (role: string) => void;
}) {
    return (
        <tr className="h-10">
            <td className="max-w-0 px-3">
                <span
                    className="flex min-w-0 items-baseline gap-2"
                    title={facts.type ? `${facts.name}: ${typeWord(facts.type)}` : facts.name}
                >
                    <span className="max-w-full shrink-0 truncate font-mono">{facts.name}</span>
                    <span className="hidden min-w-0 truncate text-sm text-muted-foreground @xs:inline @4xl:hidden">
                        {facts.samples.join(" · ")}
                    </span>
                </span>
            </td>
            <td className="hidden px-3 whitespace-nowrap text-sm text-muted-foreground @2xl:table-cell">
                {facts.type ? typeWord(facts.type) : "–"}
            </td>
            <td className="hidden max-w-0 px-3 @4xl:table-cell">
                <span
                    className="block truncate text-sm text-muted-foreground"
                    title={facts.samples.join("\n")}
                >
                    {facts.samples.join(" · ") || "–"}
                </span>
            </td>
            <td className="hidden px-3 text-right text-sm tabular-nums @xs:table-cell">
                {facts.distinct === null ? (
                    "–"
                ) : (
                    <span title={distinctNote(facts.distinct, combined)}>
                        {`≈${count(facts.distinct)}`}
                    </span>
                )}
            </td>
            <td className="py-1 pr-1.5 pl-0 text-right">
                <SegmentedTabs size="sm" tabs={ROLE_TABS} active={role} onSelect={onRole} />
            </td>
        </tr>
    );
}

function ColumnList({
    facts,
    mapping,
    combined,
    onRole,
}: {
    facts: ColumnFacts[];
    mapping: ColumnMapping;
    combined: boolean;
    onRole: (column: string, role: ColumnRole | null) => void;
}) {
    return (
        <div className="@container max-h-[28rem] overflow-y-auto rounded-lg border">
            <table className="w-full table-fixed border-collapse">
                <thead className="sticky top-0 z-[1] bg-card text-left text-sm text-muted-foreground">
                    <tr className="h-8 border-b">
                        <th className="px-3 font-normal">Column</th>
                        <th className="hidden w-32 px-3 font-normal @2xl:table-cell">Type</th>
                        <th className="hidden px-3 font-normal @4xl:table-cell">Values</th>
                        <th className="hidden w-20 px-3 text-right font-normal @xs:table-cell">
                            Distinct
                        </th>
                        <th className="w-64 pr-3 text-right font-normal">Use as</th>
                    </tr>
                </thead>
                <tbody className="divide-y">
                    {facts.map((item) => (
                        <ColumnRow
                            key={item.name}
                            facts={item}
                            role={roleOf(mapping, item.name) ?? NONE}
                            combined={combined}
                            onRole={(role) =>
                                onRole(item.name, role === NONE ? null : (role as ColumnRole))
                            }
                        />
                    ))}
                </tbody>
            </table>
        </div>
    );
}

function ColumnSelect({
    id,
    label,
    value,
    columns,
    onChange,
}: {
    id: string;
    label: string;
    value: string;
    columns: string[];
    onChange: (column: string) => void;
}) {
    return (
        <Select value={value} onValueChange={(next) => onChange(String(next ?? ""))}>
            <SelectTrigger id={id} aria-label={label} className="w-full">
                <SelectValue placeholder="Pick a column" />
            </SelectTrigger>
            <SelectContent>
                {columns.map((column) => (
                    <SelectItem key={column} value={column}>
                        <span className="font-mono">{column}</span>
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function ValueSelect({
    id,
    label,
    value,
    values,
    onChange,
}: {
    id: string;
    label: string;
    value: string;
    values: string[];
    onChange: (value: string) => void;
}) {
    const choices = values.includes(value) || !value ? values : [value, ...values];
    if (choices.length === 0) {
        return (
            <Input
                id={id}
                aria-label={label}
                value={value}
                onChange={(event) => onChange(event.target.value)}
            />
        );
    }
    return (
        <Select value={value} onValueChange={(next) => onChange(String(next ?? ""))}>
            <SelectTrigger id={id} aria-label={label} className="w-full">
                <SelectValue placeholder="Pick a value" />
            </SelectTrigger>
            <SelectContent>
                {choices.map((choice) => (
                    <SelectItem key={choice} value={choice}>
                        {choice}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function ChatFields({
    mapping,
    columns,
    onChange,
}: {
    mapping: ColumnMapping;
    columns: string[];
    onChange: (mapping: ColumnMapping) => void;
}) {
    return (
        <FormRows labels="narrow">
            <FormRow
                id="mapping-messages"
                label="Messages"
                tip="A column of user and assistant turns, as in OpenAI's chat format. The last assistant turn is the answer."
            >
                <FormControl>
                    <ColumnSelect
                        id="mapping-messages"
                        label="Messages column"
                        value={mapping.messages ?? ""}
                        columns={columns}
                        onChange={(messages) => onChange({ ...mapping, messages })}
                    />
                </FormControl>
            </FormRow>
        </FormRows>
    );
}

const TURN_FIELDS: { key: keyof MappingTurns; label: string; tip: string }[] = [
    {
        key: "conversation",
        label: "Conversation",
        tip: "Rows with the same value are one conversation.",
    },
    { key: "role", label: "Role", tip: "Says who wrote each turn." },
    { key: "content", label: "Text", tip: "The text of each turn." },
    { key: "order", label: "Order", tip: "Puts the turns of a conversation in order." },
];

function TurnFields({
    mapping,
    columns,
    facts,
    onChange,
}: {
    mapping: ColumnMapping;
    columns: string[];
    facts: ColumnFacts[];
    onChange: (mapping: ColumnMapping) => void;
}) {
    const turns = mapping.turns;
    if (!turns) {
        return null;
    }
    const set = (change: Partial<MappingTurns>) =>
        onChange({ ...mapping, turns: { ...turns, ...change } });
    const values = facts.find((item) => item.name === turns.role)?.samples ?? [];
    return (
        <FormRows labels="narrow">
            {TURN_FIELDS.map((field) => (
                <FormRow
                    key={field.key}
                    id={`turns-${field.key}`}
                    label={field.label}
                    tip={field.tip}
                >
                    <FormControl>
                        <ColumnSelect
                            id={`turns-${field.key}`}
                            label={`${field.label} column`}
                            value={turns[field.key]}
                            columns={columns}
                            onChange={(column) => set({ [field.key]: column })}
                        />
                    </FormControl>
                </FormRow>
            ))}
            <FormRow id="turns-user" label="User turns" tip="The role value of the user's turns.">
                <FormControl width="short">
                    <ValueSelect
                        id="turns-user"
                        label="Role value of the user's turns"
                        value={turns.user}
                        values={values}
                        onChange={(user) => set({ user })}
                    />
                </FormControl>
            </FormRow>
            <FormRow
                id="turns-assistant"
                label="Assistant turns"
                tip="The role value of the answers. Turns with other roles are left out."
            >
                <FormControl width="short">
                    <ValueSelect
                        id="turns-assistant"
                        label="Role value of the assistant's turns"
                        value={turns.assistant}
                        values={values}
                        onChange={(assistant) => set({ assistant })}
                    />
                </FormControl>
            </FormRow>
        </FormRows>
    );
}

function ConditionRow({
    condition,
    columns,
    label,
    onChange,
    onRemove,
}: {
    condition: MappingCondition;
    columns: string[];
    label: string;
    onChange: (condition: MappingCondition) => void;
    onRemove: () => void;
}) {
    return (
        <div className="grid w-full min-w-0 grid-cols-[minmax(0,1fr)_8rem_minmax(0,1fr)_auto] items-center gap-2">
            <div className="min-w-0">
                <ColumnSelect
                    id={`${label.toLowerCase().replaceAll(" ", "-")}-column`}
                    label={`${label}: column`}
                    value={condition.column}
                    columns={columns}
                    onChange={(column) => onChange({ ...condition, column })}
                />
            </div>
            <Select
                value={condition.op}
                onValueChange={(next) =>
                    next && onChange({ ...condition, op: next as MappingCondition["op"] })
                }
            >
                <SelectTrigger aria-label={`${label}: comparison`} className="w-full">
                    <SelectValue />
                </SelectTrigger>
                <SelectContent>
                    {OPS.map((op) => (
                        <SelectItem key={op.key} value={op.key}>
                            {op.label}
                        </SelectItem>
                    ))}
                </SelectContent>
            </Select>
            {needsValue(condition.op) ? (
                <Input
                    aria-label={`${label}: value`}
                    placeholder="Value"
                    value={condition.value}
                    onChange={(event) => onChange({ ...condition, value: event.target.value })}
                    className="min-w-0"
                />
            ) : (
                <span />
            )}
            <Button
                variant="ghost"
                size="icon-sm"
                aria-label={`Remove ${label.toLowerCase()}`}
                onClick={onRemove}
            >
                <IconX />
            </Button>
        </div>
    );
}

const CONDITION_GROUPS: Record<
    ConditionList,
    { title: string; add: string; empty: string; tip: string; noun: string }
> = {
    filters: {
        title: "Filters",
        add: "Add filter",
        empty: "Every row is kept",
        tip: "Keeps only the rows where every filter matches. Values compare as the column's type, so numbers and dates compare as numbers and dates.",
        noun: "Filter",
    },
    hold_out: {
        title: "Held-out rows",
        add: "Hold out rows",
        empty: "Rows are held out at random",
        tip: "Rows where every condition matches are always held out: scored, never trained on. The usual share is still held out at random from the rest.",
        noun: "Hold out",
    },
};

function ConditionsGroup({
    list,
    mapping,
    columns,
    onChange,
}: {
    list: ConditionList;
    mapping: ColumnMapping;
    columns: string[];
    onChange: (mapping: ColumnMapping) => void;
}) {
    const group = CONDITION_GROUPS[list];
    const conditions = mapping[list];
    const set = (next: MappingCondition[]) => onChange({ ...mapping, [list]: next });
    const add = (
        <Button
            variant="outline"
            size="sm"
            onClick={() => set([...conditions, blankCondition(columns)])}
        >
            <IconPlus />
            {group.add}
        </Button>
    );
    return (
        <FormGroup title={group.title}>
            {conditions.length === 0 ? (
                <FormRow label={group.noun} tip={group.tip} detail={group.empty}>
                    {add}
                </FormRow>
            ) : (
                <>
                    {conditions.map((condition, index) => (
                        <FormRow
                            key={`${list}-${index.toString()}`}
                            label={index === 0 ? "Where" : "And"}
                            tip={index === 0 ? group.tip : undefined}
                        >
                            <ConditionRow
                                condition={condition}
                                columns={columns}
                                label={`${group.noun} ${index + 1}`}
                                onChange={(next) =>
                                    set(conditions.map((item, at) => (at === index ? next : item)))
                                }
                                onRemove={() => set(conditions.filter((_, at) => at !== index))}
                            />
                        </FormRow>
                    ))}
                    <FormRow label="">{add}</FormRow>
                </>
            )}
        </FormGroup>
    );
}

function SqlPanel({
    compiled,
    error,
    onEdit,
}: {
    compiled: MappingSqlInfo | null;
    error: unknown;
    onEdit: () => void;
}) {
    return (
        <section aria-label="SQL these columns write" className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
                <h3 className="font-medium">SQL</h3>
                <span className="min-w-0 truncate text-sm text-muted-foreground">
                    What these columns run, in DuckDB SQL
                </span>
                <Button variant="outline" size="sm" className="ml-auto" onClick={onEdit}>
                    <IconCode />
                    Edit SQL
                </Button>
            </div>
            {error ? (
                <p className="text-sm text-destructive">{errorText(error)}</p>
            ) : (
                <SqlEditor
                    value={compiled?.sql ?? ""}
                    readOnly
                    minLines={4}
                    maxLines={16}
                    aria-label="SQL these columns write"
                    placeholder="Pick the input and the answer to see the SQL."
                />
            )}
        </section>
    );
}

export function ColumnsMode({
    draft,
    sources,
    cleanupDefaults,
    compiled,
    compileError,
    proposal,
    onChange,
    onPick,
    onSwitch,
}: {
    draft: Draft;
    sources: SourceSummary[];
    cleanupDefaults: CleanupDefaults;
    compiled: MappingSqlInfo | null;
    compileError: unknown;
    proposal: ProposalActions;
    onChange: (draft: Draft) => void;
    onPick: (ids: string[]) => void;
    onSwitch: () => void;
}) {
    const chosen = chosenSources(draft, sources);
    const columns = sharedColumns(chosen);
    const stats = useSourcesStats(chosen.map((item) => item.id)).map((item) => item.data);
    const facts = columnFacts(chosen, stats, columns);
    const mapping = draft.mapping;
    const shape = shapeOf(mapping);
    const setMapping = (next: ColumnMapping) => onChange({ ...draft, mapping: next });
    const proposedNow =
        draft.proposed && sameProposal(mapping, draft.proposed.mapping)
            ? proposedColumns(draft.proposed.mapping)
            : new Set<string>();
    return (
        <div className={`flex min-w-0 flex-col ${FORM_ROW_GAP}`}>
            <SourcePicker draft={draft} sources={sources} onPick={onPick} />
            {chosen.length > 1 && columns.length === 0 ? (
                <p className="text-muted-foreground">
                    These sources share no column names.{" "}
                    <Button variant="link" className="h-auto p-0" onClick={onSwitch}>
                        Write SQL
                    </Button>{" "}
                    to join them or map their columns.
                </p>
            ) : chosen.length > 0 ? (
                <>
                    <ProposalPanel draft={draft} actions={proposal} />
                    <FormRows labels="compact">
                        <FormRow label="Rows hold">
                            <SegmentedTabs
                                size="sm"
                                tabs={SHAPES}
                                active={shape}
                                onSelect={(next) =>
                                    setMapping(withShape(mapping, next as Shape, columns))
                                }
                            />
                        </FormRow>
                    </FormRows>
                    {shape === "pair" && (
                        <>
                            <RoleSummary mapping={mapping} proposal={proposedNow} />
                            <div className="flex flex-col gap-2">
                                {chosen.length > 1 && (
                                    <p className="text-sm text-muted-foreground">
                                        Rows from {chosen.length} sources are combined by column
                                        name; the list shows the columns they share.
                                    </p>
                                )}
                                <ColumnList
                                    facts={facts}
                                    mapping={mapping}
                                    combined={chosen.length > 1}
                                    onRole={(column, role) =>
                                        onChange(withColumnRole(draft, sources, column, role))
                                    }
                                />
                                {mapping.answers.length > 1 && (
                                    <p className="text-sm text-muted-foreground">
                                        Several answer columns become one JSON object, a field for
                                        each, as Extract expects.
                                    </p>
                                )}
                            </div>
                            <CheckboxField
                                label="Skip rows with no answer"
                                checked={mapping.skip_empty}
                                onCheckedChange={(checked) =>
                                    setMapping({ ...mapping, skip_empty: checked === true })
                                }
                            />
                        </>
                    )}
                    {shape === "chat" && (
                        <ChatFields mapping={mapping} columns={columns} onChange={setMapping} />
                    )}
                    {shape === "turns" && (
                        <TurnFields
                            mapping={mapping}
                            columns={columns}
                            facts={facts}
                            onChange={setMapping}
                        />
                    )}
                    <ConditionsGroup
                        list="filters"
                        mapping={mapping}
                        columns={columns}
                        onChange={setMapping}
                    />
                    {shape !== "turns" && (
                        <ConditionsGroup
                            list="hold_out"
                            mapping={mapping}
                            columns={columns}
                            onChange={setMapping}
                        />
                    )}
                    {shape === "pair" && (
                        <CleanupGroup
                            cleanup={draft.cleanup}
                            defaults={cleanupDefaults}
                            onChange={(cleanup) => onChange({ ...draft, cleanup })}
                        />
                    )}
                    <SqlPanel compiled={compiled} error={compileError} onEdit={onSwitch} />
                </>
            ) : null}
        </div>
    );
}
