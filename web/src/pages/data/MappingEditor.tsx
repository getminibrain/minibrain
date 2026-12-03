import { IconCode } from "@tabler/icons-react";
import {
    Button,
    CheckboxField,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    SegmentedTabs,
    SqlEditor,
} from "obp-ui";
import type { ReactNode } from "react";
import type { SourceSummary } from "~/api/client";
import type { MappingSqlInfo } from "~/api/mappingQueries";
import { useSourcesStats } from "~/api/queries";
import { FORM_GROUP_RULE, FORM_ROW_GAP, FormGroup, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { count, errorText } from "~/lib/format";
import { type CleanupDefaults, CleanupGroup } from "./CleanupGroup";
import { type ColumnFacts, columnFacts } from "./columnFacts";
import { typeWord } from "./columnTypes";
import { type Draft, chosenSources, withColumnRole } from "./draft";
import {
    type ColumnMapping,
    type ColumnRole,
    type Shape,
    roleOf,
    shapeOf,
    withShape,
} from "./mapping";
import { ChatFields, ConditionRows, TurnFields } from "./mappingFields";
import { type ProposalActions, ProposalPanel, ProposeButton } from "./mappingProposal";
import { SourcePicker } from "./mappingSource";
import { sharedColumns } from "./sql";

const NONE = "none";

const ROLE_TABS = [
    { key: "input", label: "Input", tip: "Text the model reads" },
    {
        key: "context",
        label: "Context",
        tip: "Added below the input as numbered sources: [1] name, then the value",
    },
    { key: "answer", label: "Answer", tip: "The answer it should give" },
    { key: NONE, label: "—", tip: "Not used" },
];

const SHAPES = [
    { key: "pair", label: "Input and answer" },
    { key: "chat", label: "Chat column" },
    { key: "turns", label: "One row a turn" },
];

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
        <Collapsible className={`flex flex-col gap-3 ${FORM_GROUP_RULE}`}>
            <div className="flex min-h-8 items-center gap-2">
                <CollapsibleTrigger>SQL</CollapsibleTrigger>
                <span className="min-w-0 truncate text-sm text-muted-foreground">
                    What these columns run, in DuckDB SQL
                </span>
                <Button variant="outline" size="sm" className="ml-auto" onClick={onEdit}>
                    <IconCode />
                    Edit SQL
                </Button>
            </div>
            <CollapsibleContent>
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
            </CollapsibleContent>
        </Collapsible>
    );
}

function missingRoles(mapping: ColumnMapping): string | null {
    if (mapping.inputs.length > 0 && mapping.answers.length > 0) {
        return null;
    }
    if (mapping.inputs.length === 0 && mapping.answers.length === 0) {
        return "Use one column as the input and one as the answer.";
    }
    return mapping.inputs.length === 0
        ? "Use a column as the input, the text the model reads."
        : "Use a column as the answer, the output the model should give.";
}

export function ColumnsMode({
    draft,
    sources,
    cleanupDefaults,
    compiled,
    compileError,
    proposal,
    modes,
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
    modes: ReactNode;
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
    const mappable = chosen.length > 0 && (chosen.length === 1 || columns.length > 0);
    const missing = shape === "pair" ? missingRoles(mapping) : null;
    return (
        <div className={`flex min-w-0 flex-col ${FORM_ROW_GAP}`}>
            <div className="flex min-h-8 flex-wrap items-center justify-between gap-2">
                {modes}
                {mappable && !draft.proposed && <ProposeButton actions={proposal} />}
            </div>
            <ErrorLine error={proposal.error} />
            <FormRows labels="narrow">
                <SourcePicker draft={draft} sources={sources} onPick={onPick} />
                {mappable && (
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
                )}
            </FormRows>
            {chosen.length > 1 && columns.length === 0 ? (
                <p className="text-muted-foreground">
                    These sources share no column names.{" "}
                    <Button variant="link" className="h-auto p-0" onClick={onSwitch}>
                        Write SQL
                    </Button>{" "}
                    to join them or map their columns.
                </p>
            ) : mappable ? (
                <>
                    <ProposalPanel draft={draft} actions={proposal} />
                    {shape === "pair" && (
                        <div className="flex flex-col gap-2">
                            {chosen.length > 1 && (
                                <p className="text-sm text-muted-foreground">
                                    Rows from {chosen.length} sources are combined by column name;
                                    the list shows the columns they share.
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
                            {missing && <p className="text-sm text-muted-foreground">{missing}</p>}
                            {mapping.answers.length > 1 && (
                                <p className="text-sm text-muted-foreground">
                                    Several answer columns become one JSON object, a field for each,
                                    as Extract expects.
                                </p>
                            )}
                        </div>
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
                    <FormGroup title="Rows">
                        {shape === "pair" && (
                            <FormRow label="No answer">
                                <CheckboxField
                                    label="Skip those rows"
                                    checked={mapping.skip_empty}
                                    onCheckedChange={(checked) =>
                                        setMapping({ ...mapping, skip_empty: checked === true })
                                    }
                                />
                            </FormRow>
                        )}
                        <ConditionRows
                            list="filters"
                            mapping={mapping}
                            columns={columns}
                            onChange={setMapping}
                        />
                        {shape !== "turns" && (
                            <ConditionRows
                                list="hold_out"
                                mapping={mapping}
                                columns={columns}
                                onChange={setMapping}
                            />
                        )}
                    </FormGroup>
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
