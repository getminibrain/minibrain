import type { components } from "~/api/schema";

type Schemas = components["schemas"];
export type ApiMapping = Schemas["ColumnMapping"];
export type MappingCondition = Required<Schemas["MappingCondition"]>;
export type MappingTurns = Required<Schemas["MappingTurns"]>;
export type MappingProposal = Schemas["MappingProposal"];
export type MappingReason = Schemas["MappingReason"];
export type ConditionOp = MappingCondition["op"];
export type ColumnMapping = {
    inputs: string[];
    context: string[];
    answers: string[];
    messages: string | null;
    turns: MappingTurns | null;
    filters: MappingCondition[];
    hold_out: MappingCondition[];
    skip_empty: boolean;
};
export type Shape = "pair" | "chat" | "turns";
export type ColumnRole = "input" | "context" | "answer";
export type ConditionList = "filters" | "hold_out";

export const EMPTY_MAPPING: ColumnMapping = {
    inputs: [],
    context: [],
    answers: [],
    messages: null,
    turns: null,
    filters: [],
    hold_out: [],
    skip_empty: true,
};

function conditionsOf(list: Schemas["MappingCondition"][] | undefined): MappingCondition[] {
    return (list ?? []).map((item) => ({
        column: item.column,
        op: item.op,
        value: item.value ?? "",
    }));
}

export function fromApi(mapping: ApiMapping | null | undefined): ColumnMapping {
    if (!mapping) {
        return EMPTY_MAPPING;
    }
    const turns = mapping.turns;
    return {
        inputs: mapping.inputs ?? [],
        context: mapping.context ?? [],
        answers: mapping.answers ?? [],
        messages: mapping.messages ?? null,
        turns: turns
            ? { ...turns, user: turns.user ?? "user", assistant: turns.assistant ?? "assistant" }
            : null,
        filters: conditionsOf(mapping.filters),
        hold_out: conditionsOf(mapping.hold_out),
        skip_empty: mapping.skip_empty ?? true,
    };
}

export const OPS: { key: ConditionOp; label: string }[] = [
    { key: "is", label: "is" },
    { key: "is_not", label: "is not" },
    { key: "contains", label: "contains" },
    { key: "filled", label: "is filled" },
    { key: "empty", label: "is empty" },
    { key: "at_least", label: "is at least" },
    { key: "at_most", label: "is at most" },
];

const VALUELESS: ConditionOp[] = ["empty", "filled"];

const ROLE_LISTS: Record<ColumnRole, "inputs" | "context" | "answers"> = {
    input: "inputs",
    context: "context",
    answer: "answers",
};

export function shapeOf(mapping: ColumnMapping): Shape {
    if (mapping.messages) {
        return "chat";
    }
    return mapping.turns ? "turns" : "pair";
}

export function needsValue(op: ConditionOp): boolean {
    return !VALUELESS.includes(op);
}

export function readyCondition(condition: MappingCondition): boolean {
    return condition.column !== "" && (!needsValue(condition.op) || condition.value !== "");
}

export function roleOf(mapping: ColumnMapping, column: string): ColumnRole | null {
    if (mapping.inputs.includes(column)) {
        return "input";
    }
    if (mapping.context.includes(column)) {
        return "context";
    }
    return mapping.answers.includes(column) ? "answer" : null;
}

export function withRole(
    mapping: ColumnMapping,
    column: string,
    role: ColumnRole | null,
    order: string[] = [],
): ColumnMapping {
    const without = (list: string[]) => list.filter((name) => name !== column);
    const cleared = {
        ...mapping,
        inputs: without(mapping.inputs),
        context: without(mapping.context),
        answers: without(mapping.answers),
    };
    if (role === null) {
        return cleared;
    }
    const key = ROLE_LISTS[role];
    const added = [...cleared[key], column];
    const sorted =
        order.length > 0
            ? [...added].sort((left, right) => order.indexOf(left) - order.indexOf(right))
            : added;
    return { ...cleared, [key]: sorted };
}

export function withShape(mapping: ColumnMapping, shape: Shape, columns: string[]): ColumnMapping {
    const kept = { filters: mapping.filters, hold_out: shape === "turns" ? [] : mapping.hold_out };
    if (shape === "chat") {
        const messages = columns.find((name) => name === "messages") ?? columns[0] ?? "";
        return { ...EMPTY_MAPPING, ...kept, messages };
    }
    if (shape === "turns") {
        const [conversation = "", role = "", content = "", order = ""] = columns;
        return {
            ...EMPTY_MAPPING,
            ...kept,
            turns: { conversation, role, content, order, user: "user", assistant: "assistant" },
        };
    }
    return { ...EMPTY_MAPPING, ...kept };
}

export function renamedMapping(mapping: ColumnMapping, from: string, to: string): ColumnMapping {
    const swap = (name: string) => (name.toLowerCase() === from.toLowerCase() ? to : name);
    const conditions = (list: MappingCondition[]) =>
        list.map((item) => ({ ...item, column: swap(item.column) }));
    const turns = mapping.turns;
    return {
        ...mapping,
        inputs: mapping.inputs.map(swap),
        context: mapping.context.map(swap),
        answers: mapping.answers.map(swap),
        messages: mapping.messages === null ? null : swap(mapping.messages),
        turns: turns && {
            ...turns,
            conversation: swap(turns.conversation),
            role: swap(turns.role),
            content: swap(turns.content),
            order: swap(turns.order),
        },
        filters: conditions(mapping.filters),
        hold_out: conditions(mapping.hold_out),
    };
}

export function compilable(mapping: ColumnMapping): ColumnMapping {
    return {
        ...mapping,
        filters: mapping.filters.filter(readyCondition),
        hold_out: mapping.hold_out.filter(readyCondition),
    };
}

export function complete(mapping: ColumnMapping): boolean {
    const shape = shapeOf(mapping);
    if (shape === "chat") {
        return Boolean(mapping.messages);
    }
    if (shape === "turns") {
        const turns = mapping.turns;
        const named = turns ? [turns.conversation, turns.role, turns.content, turns.order] : [];
        return (
            named.every(Boolean) &&
            new Set(named).size === 4 &&
            Boolean(turns?.user) &&
            Boolean(turns?.assistant) &&
            turns?.user !== turns?.assistant
        );
    }
    return mapping.inputs.length > 0 && mapping.answers.length > 0;
}

function sameList<T>(left: T[], right: T[], same: (a: T, b: T) => boolean): boolean {
    return (
        left.length === right.length && left.every((item, index) => same(item, right[index] as T))
    );
}

function sameCondition(left: MappingCondition, right: MappingCondition): boolean {
    return left.column === right.column && left.op === right.op && left.value === right.value;
}

function sameTurns(left: MappingTurns | null | undefined, right: MappingTurns | null | undefined) {
    if (!left || !right) {
        return !left && !right;
    }
    return (
        left.conversation === right.conversation &&
        left.role === right.role &&
        left.content === right.content &&
        left.order === right.order &&
        left.user === right.user &&
        left.assistant === right.assistant
    );
}

export function sameColumns(left: ColumnMapping, right: ColumnMapping): boolean {
    const equal = (a: string, b: string) => a === b;
    return (
        sameList(left.inputs, right.inputs, equal) &&
        sameList(left.context, right.context, equal) &&
        sameList(left.answers, right.answers, equal) &&
        (left.messages ?? null) === (right.messages ?? null) &&
        sameTurns(left.turns, right.turns)
    );
}

export function sameMapping(left: ColumnMapping, right: ColumnMapping): boolean {
    return (
        sameColumns(left, right) &&
        sameList(left.filters, right.filters, sameCondition) &&
        sameList(left.hold_out, right.hold_out, sameCondition) &&
        left.skip_empty === right.skip_empty
    );
}

export function sameProposal(mapping: ColumnMapping, proposal: ColumnMapping): boolean {
    return (
        sameColumns(mapping, proposal) &&
        sameList(mapping.hold_out, proposal.hold_out, sameCondition)
    );
}

export function listed(items: string[]): string {
    if (items.length <= 1) {
        return items.join("");
    }
    return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

export function blankCondition(columns: string[]): MappingCondition {
    return { column: columns[0] ?? "", op: "is", value: "" };
}
