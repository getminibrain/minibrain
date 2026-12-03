import { IconPlus, IconX } from "@tabler/icons-react";
import { Button, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "obp-ui";
import type { SourceSummary } from "~/api/client";
import { FormControl, FormRow } from "~/components/FormRows";
import { type Draft, chosenSources } from "./draft";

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
