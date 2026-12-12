import { CheckboxField } from "obp-ui";
import type { SourceSummary } from "~/api/client";
import { FormRows } from "~/components/FormRows";
import { type Draft, chosenSources } from "./draft";
import { type ColumnMapping, type ConditionList, shapeOf } from "./mapping";
import { AddCondition, ConditionRows } from "./mappingFields";
import { sharedColumns } from "./sql";

export function mappableOf(draft: Draft, sources: SourceSummary[]): boolean {
    const chosen = chosenSources(draft, sources);
    return chosen.length > 0 && (chosen.length === 1 || sharedColumns(chosen).length > 0);
}

export function RowsStep({
    draft,
    sources,
    onChange,
}: {
    draft: Draft;
    sources: SourceSummary[];
    onChange: (draft: Draft) => void;
}) {
    const columns = sharedColumns(chosenSources(draft, sources));
    const mapping = draft.mapping;
    const shape = shapeOf(mapping);
    const setMapping = (next: ColumnMapping) => onChange({ ...draft, mapping: next });
    const holdOut = shape !== "turns";
    const adds = [
        mapping.filters.length === 0 && "filters",
        holdOut && mapping.hold_out.length === 0 && "hold_out",
    ].filter((list): list is ConditionList => Boolean(list));
    return (
        <div className="flex flex-col gap-3">
            {shape === "pair" && (
                <CheckboxField
                    label="Skip rows without an answer"
                    checked={mapping.skip_empty}
                    onCheckedChange={(checked) =>
                        setMapping({ ...mapping, skip_empty: checked === true })
                    }
                />
            )}
            {(mapping.filters.length > 0 || (holdOut && mapping.hold_out.length > 0)) && (
                <FormRows labels="narrow">
                    <ConditionRows
                        list="filters"
                        mapping={mapping}
                        columns={columns}
                        onChange={setMapping}
                    />
                    {holdOut && (
                        <ConditionRows
                            list="hold_out"
                            mapping={mapping}
                            columns={columns}
                            onChange={setMapping}
                        />
                    )}
                </FormRows>
            )}
            {adds.length > 0 && (
                <div className="flex flex-wrap gap-2">
                    {adds.map((list) => (
                        <AddCondition
                            key={list}
                            list={list}
                            mapping={mapping}
                            columns={columns}
                            onChange={setMapping}
                        />
                    ))}
                </div>
            )}
        </div>
    );
}
