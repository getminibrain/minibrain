import { IconPlus, IconX } from "@tabler/icons-react";
import {
    Button,
    Input,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { FormRow } from "~/components/FormRows";
import {
    type ColumnMapping,
    type ConditionList,
    type MappingCondition,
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
    { label: string; first: string; add: string; tip: string; noun: string }
> = {
    filters: {
        label: "Filter",
        first: "Keep rows where",
        add: "Add filter",
        tip: "Keeps only the rows where every filter matches. Values compare as the column's type, so numbers and dates compare as numbers and dates.",
        noun: "Filter",
    },
    hold_out: {
        label: "Hold out",
        first: "Hold out where",
        add: "Hold out rows",
        tip: "Rows where every condition matches are always held out: scored, never trained on. The usual share is still held out at random from the rest.",
        noun: "Hold out",
    },
};

export function AddCondition({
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
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                        onChange({
                            ...mapping,
                            [list]: [...mapping[list], blankCondition(columns)],
                        })
                    }
                >
                    <IconPlus />
                    {group.label}
                </Button>
            </TooltipTrigger>
            <TooltipContent className="max-w-72">{group.tip}</TooltipContent>
        </Tooltip>
    );
}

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
        return null;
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
