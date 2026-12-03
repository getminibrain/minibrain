import { IconPlus, IconX } from "@tabler/icons-react";
import {
    Button,
    Input,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import type { ColumnFacts } from "./columnFacts";
import {
    type ColumnMapping,
    type ConditionList,
    type MappingCondition,
    type MappingTurns,
    OPS,
    blankCondition,
    needsValue,
} from "./mapping";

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

export function ChatFields({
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

export function TurnFields({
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

const CONDITION_ROWS: Record<
    ConditionList,
    { label: string; first: string; add: string; empty: string; tip: string; noun: string }
> = {
    filters: {
        label: "Filter",
        first: "Keep rows where",
        add: "Add filter",
        empty: "Every row is kept",
        tip: "Keeps only the rows where every filter matches. Values compare as the column's type, so numbers and dates compare as numbers and dates.",
        noun: "Filter",
    },
    hold_out: {
        label: "Hold out",
        first: "Hold out where",
        add: "Hold out rows",
        empty: "Rows are held out at random",
        tip: "Rows where every condition matches are always held out: scored, never trained on. The usual share is still held out at random from the rest.",
        noun: "Hold out",
    },
};

export function ConditionRows({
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
    const group = CONDITION_ROWS[list];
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
    if (conditions.length === 0) {
        return (
            <FormRow label={group.label} tip={group.tip}>
                {add}
                <span className="text-sm text-muted-foreground">{group.empty}</span>
            </FormRow>
        );
    }
    return (
        <>
            {conditions.map((condition, index) => (
                <FormRow
                    key={`${list}-${index.toString()}`}
                    label={index === 0 ? group.first : "And"}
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
    );
}
