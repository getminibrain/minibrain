import { IconPlus, IconX } from "@tabler/icons-react";
import { Button, PickDialog, type PickOption, buttonVariants, cn } from "obp-ui";
import type { SourceSummary } from "~/api/client";
import { FormControl, FormRow } from "~/components/FormRows";
import { type Draft, chosenSources } from "./draft";

function sourceOptions(sources: SourceSummary[]): PickOption[] {
    return sources.map((item) => ({
        value: String(item.id),
        label: item.name,
        meta: <span className="font-mono">{item.table}</span>,
        text: `${item.name} ${item.table}`,
    }));
}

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
        <PickDialog
            id={id}
            title="Choose a source"
            value={value || null}
            placeholder={placeholder}
            empty="No source matches."
            onChange={onChange}
            options={sourceOptions(sources)}
        />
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
        <PickDialog
            id="dataset-combine"
            title="Combine with another source"
            ariaLabel="Combine with another source"
            value={null}
            empty="No source matches."
            onChange={onAdd}
            options={sourceOptions(sources)}
            className={cn(buttonVariants({ variant: "outline" }), "shrink-0")}
            trigger={
                <>
                    <IconPlus className="size-4" />
                    Combine
                </>
            }
        />
    );
}

export function SourcePicker({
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
        <>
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
                <FormRow label="Combined with" align="start">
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
        </>
    );
}
