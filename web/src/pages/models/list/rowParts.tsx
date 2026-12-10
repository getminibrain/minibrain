import { IconChevronRight } from "@tabler/icons-react";
import { Checkbox, StatusDot, cn } from "obp-ui";
import type { KeyboardEvent, MouseEvent, ReactNode } from "react";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import type { HealthAction } from "~/components/models/HealthStatus";
import type { Abilities } from "~/lib/access";
import type { Entry } from "../entries";
import { Muted } from "./cells";
import { COLUMNS, type Column } from "./filters";
import { type ListModel, liveState } from "./model";

export type Handlers = {
    open: (href: string) => void;
    peek: (model: ListModel) => void;
    makeLive: (model: ListModel, version: ModelVersionRow) => void;
    compare: (model: ListModel, numbers: [number, number]) => void;
    edit: (row: ModelRow) => void;
    duplicate: (row: ModelRow) => void;
    switchBase: (row: ModelRow, preferred: string | null) => void;
    createFrom: (row: ModelRow) => void;
    deploy: (rows: ModelRow[]) => void;
    undeploy: (rows: ModelRow[]) => void;
    remove: (entries: Entry[]) => void;
    health: (row: ModelRow, action: HealthAction) => void;
    retryTeardown: (row: ModelRow) => void;
    retryDownload: (row: ModelRow) => void;
    cancelTransfer: (row: ModelRow) => void;
};

export type RowProps = {
    id: string;
    nested: boolean;
    focused: boolean;
    selected: boolean;
    selecting: boolean;
    selectable: boolean;
    peeked: boolean;
    columns: Column[];
    can: Abilities;
    onFocus: () => void;
    onKey: (event: KeyboardEvent<HTMLLIElement>) => void;
    onSelect: (on: boolean) => void;
    open: () => void;
};

export const ROW_STATE =
    "relative cursor-pointer outline-none hover:bg-secondary focus-visible:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset data-[state=selected]:bg-accent data-[peeked=true]:bg-accent data-[state=selected]:[&_.text-primary]:text-accent-foreground";

export const ROW_GRID =
    "col-span-full grid grid-cols-subgrid items-center [&>:first-child]:pl-4 [&>:last-child]:pr-4";

export const CELL_HIT =
    "group/hit relative z-10 flex shrink-0 cursor-pointer items-center outline-none disabled:pointer-events-none disabled:opacity-50";

export const HIT_FACE =
    "flex shrink-0 items-center justify-center rounded-md text-foreground group-hover/hit:bg-accent group-focus-visible/hit:ring-2 group-focus-visible/hit:ring-ring";

function fromControl(event: MouseEvent): boolean {
    return (event.target as HTMLElement).closest("a,button,label,input,[role=menuitem]") !== null;
}

export function rowEvents(props: RowProps, child: boolean) {
    return {
        id: props.id,
        tabIndex: props.focused ? 0 : -1,
        onFocus: props.onFocus,
        onKeyDown: props.onKey,
        "data-peeked": props.peeked ? "true" : undefined,
        "data-state": props.selected ? "selected" : undefined,
        onClick: (event: MouseEvent<HTMLLIElement>) => {
            if (fromControl(event)) {
                return;
            }
            if (child && props.selecting && props.selectable) {
                props.onSelect(!props.selected);
                return;
            }
            props.open();
        },
    };
}

export function Cells({
    columns,
    cells,
}: {
    columns: Column[];
    cells: Partial<Record<Column, ReactNode>>;
}) {
    return (
        <>
            {COLUMNS.filter((column) => columns.includes(column.id)).map((column) => (
                <div key={column.id} data-column={column.id} className="min-w-0">
                    {cells[column.id] ?? null}
                </div>
            ))}
        </>
    );
}

export function Chevron({
    name,
    expandable,
    expanded,
    noun,
    onToggle,
}: {
    name: string;
    expandable: boolean;
    expanded: boolean;
    noun: string;
    onToggle: () => void;
}) {
    if (!expandable) {
        return <span aria-hidden="true" className="size-6 shrink-0" />;
    }
    return (
        <button
            type="button"
            tabIndex={-1}
            aria-expanded={expanded}
            aria-label={`${expanded ? "Hide" : "Show"} ${noun} of ${name}`}
            className={cn(CELL_HIT, "-my-3 -ml-4 w-10 justify-end self-stretch")}
            onClick={onToggle}
        >
            <span className={cn(HIT_FACE, "size-6")}>
                <IconChevronRight
                    aria-hidden="true"
                    className={cn(
                        "size-3 transition-transform duration-100 motion-reduce:transition-none",
                        expanded && "rotate-90",
                    )}
                />
            </span>
        </button>
    );
}

export function Milliseconds({ value }: { value: number | null | undefined }) {
    if (value === null || value === undefined) {
        return <Muted />;
    }
    return <span className="tabular-nums">{`${Math.round(value)} ms`}</span>;
}

export function ChildBox({
    label,
    selected,
    selectable,
    onSelect,
}: {
    label: string;
    selected: boolean;
    selectable: boolean;
    onSelect: (on: boolean) => void;
}) {
    return (
        <>
            <span aria-hidden="true" className="size-6 shrink-0" />
            {selectable ? (
                <label className="relative z-10 -my-2 flex w-8 shrink-0 cursor-pointer items-center justify-center self-stretch">
                    <Checkbox
                        tabIndex={-1}
                        aria-label={label}
                        checked={selected}
                        onCheckedChange={(value) => onSelect(value === true)}
                    />
                </label>
            ) : (
                <span aria-hidden="true" className="w-8 shrink-0" />
            )}
        </>
    );
}

export function LiveDot({ row, live }: { row: ModelRow; live: boolean }) {
    const state = liveState(row);
    return (
        <StatusDot
            tone={state.tone}
            state={state.state}
            active={state.active}
            waiting={state.waiting}
            label={state.text}
            className={cn(!live && "invisible")}
        />
    );
}
