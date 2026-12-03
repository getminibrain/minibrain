import { IconSearch } from "@tabler/icons-react";
import {
    Busy,
    Button,
    Kbd,
    Popover,
    PopoverContent,
    PopoverTrigger,
    SearchList,
    Skeleton,
} from "obp-ui";
import { type KeyboardEvent as ReactKeyboardEvent, type Ref, useState } from "react";
import { useSuggestedLabels } from "~/api/feedbackQueries";
import type { components } from "~/api/schema";
import { editsText, plainKey } from "~/lib/keys";

export type SuggestedLabel = components["schemas"]["SuggestedLabel"];
type Source = SuggestedLabel["sources"][number];
type LabelKey = { label: string } | "other";

const PICK_KEYS = ["1", "2", "3"];
const OTHER_KEY = "o";
const SKELETON_WIDTHS = ["w-40", "w-44", "w-36"];
const NOTES: Record<Source, string> = {
    model: "model",
    reference: "reference",
    confused: "often confused",
    sent: "suggested",
    common: "most common",
    first: "first label",
};

function noteOf(item: SuggestedLabel): string {
    return item.sources.map((source) => NOTES[source]).join(", ");
}

export function labelKey(event: KeyboardEvent, suggestions: SuggestedLabel[]): LabelKey | null {
    if (!plainKey(event) || editsText(event.target)) {
        return null;
    }
    if (event.key.toLowerCase() === OTHER_KEY) {
        return "other";
    }
    const index = PICK_KEYS.indexOf(event.key);
    const found = index < 0 ? undefined : suggestions[index];
    return found ? { label: found.label } : null;
}

function onLabelKey(
    event: ReactKeyboardEvent,
    suggestions: SuggestedLabel[],
    pick: (label: string) => void,
    openOther: () => void,
) {
    const action = labelKey(event.nativeEvent, suggestions);
    if (action === null) {
        return;
    }
    event.preventDefault();
    if (action === "other") {
        openOther();
    } else {
        pick(action.label);
    }
}

function OtherLabel({
    labels,
    open,
    onOpenChange,
    onPick,
    chosen,
    disabled,
}: {
    labels: string[];
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onPick: (label: string) => void;
    chosen: string | null;
    disabled: boolean;
}) {
    return (
        <Popover open={open} onOpenChange={onOpenChange}>
            <PopoverTrigger asChild>
                <Button
                    variant={chosen ? "secondary" : "outline"}
                    aria-pressed={chosen ? true : undefined}
                    disabled={disabled || labels.length === 0}
                >
                    <IconSearch aria-hidden="true" />
                    {chosen ?? "Other…"}
                    <Kbd>O</Kbd>
                </Button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-96 p-2">
                <SearchList
                    items={labels}
                    itemKey={(label) => label}
                    itemText={(label) => label}
                    renderItem={(label) => <span className="min-w-0 truncate">{label}</span>}
                    onPick={(label) => {
                        onOpenChange(false);
                        onPick(label);
                    }}
                    label="Search every label"
                    placeholder={`Search ${labels.length} labels`}
                    empty="No label matches."
                />
            </PopoverContent>
        </Popover>
    );
}

function LabelPicksLoading() {
    return (
        <Busy label="Loading suggested labels" className="flex flex-wrap items-center gap-2">
            {SKELETON_WIDTHS.map((width) => (
                <Skeleton key={width} className={`h-8 ${width}`} />
            ))}
        </Busy>
    );
}

type PicksProps = {
    labels: string[];
    onPick: (label: string) => void;
    value?: string;
    picking?: string | null;
    disabled?: boolean;
    id?: string;
    groupRef?: Ref<HTMLFieldSetElement>;
};

export function LabelPicks({
    suggestions,
    labels,
    onPick,
    other,
    onOtherChange,
    value,
    picking = null,
    disabled = false,
    id,
    groupRef,
}: PicksProps & {
    suggestions: SuggestedLabel[];
    other: boolean;
    onOtherChange: (open: boolean) => void;
}) {
    const shown = suggestions.slice(0, PICK_KEYS.length);
    const choosing = value !== undefined;
    const elsewhere = choosing && value && !shown.some((item) => item.label === value);
    return (
        <fieldset
            id={id}
            ref={groupRef}
            tabIndex={-1}
            aria-label="Suggested labels"
            className="flex flex-wrap items-center gap-2 outline-none"
        >
            {shown.map((item, index) => {
                const chosen = choosing && value === item.label;
                return (
                    <Button
                        key={item.label}
                        variant={chosen ? "secondary" : "outline"}
                        aria-pressed={choosing ? chosen : undefined}
                        onClick={() => onPick(item.label)}
                        disabled={disabled}
                        loading={picking === item.label}
                    >
                        {item.label}
                        <span className="text-sm font-normal text-muted-foreground">
                            {noteOf(item)}
                        </span>
                        <Kbd>{PICK_KEYS[index]}</Kbd>
                    </Button>
                );
            })}
            <OtherLabel
                labels={labels}
                open={other}
                onOpenChange={onOtherChange}
                onPick={onPick}
                chosen={elsewhere ? (value ?? null) : null}
                disabled={disabled}
            />
        </fieldset>
    );
}

export function useLabelChoice(
    slug: string,
    input: string,
    output: string | null,
    pick: (label: string) => void,
    enabled = true,
) {
    const suggested = useSuggestedLabels(slug, input, output, enabled);
    const [other, setOther] = useState(false);
    const suggestions = suggested.data ?? [];
    return {
        suggestions,
        loading: suggested.isLoading,
        error: suggested.error,
        other,
        setOther,
        onKeyDown: (event: ReactKeyboardEvent) =>
            onLabelKey(event, suggestions, pick, () => setOther(true)),
    };
}

export type LabelChoice = ReturnType<typeof useLabelChoice>;

export function LabelChoicePicks({ choice, ...props }: PicksProps & { choice: LabelChoice }) {
    if (choice.loading) {
        return <LabelPicksLoading />;
    }
    return (
        <LabelPicks
            {...props}
            suggestions={choice.suggestions}
            other={choice.other}
            onOtherChange={choice.setOther}
        />
    );
}
