import { IconBook2, IconChevronDown, IconTable } from "@tabler/icons-react";
import {
    Button,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    InfoTip,
    SqlEditor,
    type SqlEditorHandle,
    type SqlSchema,
} from "obp-ui";
import { type RefObject, useEffect } from "react";
import type { SourceStats, SourceSummary } from "~/api/client";
import type { MappingParsed, MappingSqlInfo } from "~/api/mappingQueries";
import { useSourcesStats } from "~/api/queries";
import { FORM_ROW_GAP } from "~/components/FormRows";
import { count } from "~/lib/format";
import type { SqlProblem } from "~/lib/sqlError";
import type { CleanupDefaults } from "./CleanupGroup";
import { ColumnsMode, type ProposalActions } from "./MappingEditor";
import { columnFacts, statsSuggestion } from "./columnFacts";
import type { Draft } from "./draft";
import { DUCKDB_WORDS } from "./duckdbWords";
import { SourceIcon } from "./icons";
import { RECIPES, type RecipeSource, recipeSql } from "./recipes";
import { guessPair, mentions, quoted, starterSql } from "./sql";

export const QUERY_HELP =
    "Pick a source and the columns a model reads and answers with, or write SQL over one or more sources.";

export function Clamp({ text }: { text: unknown }) {
    return (
        <span className="line-clamp-2 max-w-xl whitespace-normal">
            {text === null || text === undefined || text === "" ? "–" : String(text)}
        </span>
    );
}

export type MappingState = {
    parsed: MappingParsed | null;
    current: boolean;
    onBack: () => void;
};

function MappingStatus({ state }: { state: MappingState }) {
    const { parsed, current } = state;
    if (!parsed) {
        return null;
    }
    if (parsed.mapping) {
        return (
            <p className="flex shrink-0 items-center gap-2 text-sm text-muted-foreground">
                <span className="min-w-0 truncate">
                    This SQL is simple enough to show as columns.
                </span>
                <Button variant="outline" size="sm" disabled={!current} onClick={state.onBack}>
                    <IconTable />
                    Back to columns
                </Button>
            </p>
        );
    }
    return (
        <p
            className="shrink-0 truncate text-sm text-muted-foreground"
            title={parsed.reason ?? undefined}
        >
            Columns cannot show this SQL: {parsed.reason}
        </p>
    );
}

const PLAIN_NAME = /^[a-z_][a-z0-9_]*$/;

function columnName(name: string): string {
    return PLAIN_NAME.test(name) ? name : quoted(name);
}

function TableList({
    sources,
    onInsert,
}: {
    sources: SourceSummary[];
    onInsert: (name: string) => void;
}) {
    const insertable =
        "rounded-sm outline-none hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring";
    return (
        <div className="flex max-h-64 min-h-0 min-w-0 flex-col rounded-lg border @2xl:max-h-none">
            <div className="border-b px-3 py-1.5 text-sm text-muted-foreground">
                Sources · click a name to add it to the query
            </div>
            {sources.length === 0 ? (
                <p className="px-3 py-2 text-muted-foreground">No sources yet.</p>
            ) : (
                <ul className="min-h-0 flex-1 divide-y overflow-y-auto">
                    {[...sources]
                        .sort((left, right) => left.table.localeCompare(right.table))
                        .map((source) => (
                            <li
                                key={source.id}
                                className="flex flex-col items-start gap-1 px-2 py-1.5"
                            >
                                <span className="flex w-full min-w-0 items-center gap-1.5">
                                    <SourceIcon
                                        source={source}
                                        className="ml-1 size-4 shrink-0 text-muted-foreground"
                                    />
                                    <button
                                        type="button"
                                        title={`Insert ${source.table}`}
                                        onClick={() => onInsert(source.table)}
                                        className={`min-w-0 truncate px-1 font-mono ${insertable}`}
                                    >
                                        {source.table}
                                    </button>
                                    {source.rows === null ? null : (
                                        <span className="ml-auto shrink-0 pr-1 text-sm text-muted-foreground tabular-nums">
                                            {`${count(source.rows)} ${source.rows === 1 ? "row" : "rows"}`}
                                        </span>
                                    )}
                                </span>
                                <span className="flex flex-wrap gap-x-1 gap-y-0.5">
                                    {source.columns.map((column) => (
                                        <button
                                            key={column.name}
                                            type="button"
                                            title={`Insert ${columnName(column.name)}`}
                                            onClick={() => onInsert(columnName(column.name))}
                                            className={`px-1 font-mono text-sm text-muted-foreground ${insertable}`}
                                        >
                                            {column.name}
                                        </button>
                                    ))}
                                </span>
                            </li>
                        ))}
                </ul>
            )}
        </div>
    );
}

function recipeSources(
    sources: SourceSummary[],
    stats: (SourceStats | undefined)[],
): (RecipeSource & { id: number })[] {
    return sources.flatMap((source, index) => {
        const names = source.columns.map((column) => column.name);
        const suggestion = statsSuggestion(stats[index], names);
        const [input, label] = guessPair(names);
        const text = suggestion?.input || input;
        const answer = suggestion?.label || label;
        return text && answer
            ? [{ id: source.id, table: source.table, input: text, label: answer }]
            : [];
    });
}

function ExamplesMenu({
    base,
    others,
    onPick,
}: {
    base: string | null;
    others: RecipeSource[];
    onPick: (sql: string) => void;
}) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm" disabled={base === null}>
                    <IconBook2 />
                    Examples
                    <IconChevronDown />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-80">
                {RECIPES.map((recipe) => {
                    const sql = base === null ? null : recipeSql(recipe, base, others);
                    const Icon = recipe.icon;
                    return (
                        <DropdownMenuItem
                            key={recipe.key}
                            disabled={sql === null}
                            onSelect={() => sql && onPick(sql)}
                            className="items-start"
                        >
                            <Icon className="mt-0.5" />
                            <span className="flex min-w-0 flex-col">
                                <span>{recipe.label}</span>
                                <span className="text-sm text-muted-foreground">
                                    {recipe.detail}
                                </span>
                            </span>
                        </DropdownMenuItem>
                    );
                })}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function editorSchema(sources: SourceSummary[], stats: (SourceStats | undefined)[]): SqlSchema {
    return Object.fromEntries(
        sources.map((source, index) => [
            source.table,
            columnFacts(
                [source],
                [stats[index]],
                source.columns.map((column) => column.name),
            ).map((facts) => ({ name: facts.name, type: facts.type, samples: facts.samples })),
        ]),
    );
}

function starterFor(draft: Draft, sources: SourceSummary[], stats: (SourceStats | undefined)[]) {
    const index = Math.max(
        0,
        sources.findIndex((item) => String(item.id) === draft.sources[0]),
    );
    const source = sources[index];
    if (!source) {
        return undefined;
    }
    const names = source.columns.map((column) => column.name);
    const suggestion = statsSuggestion(stats[index], names);
    const [input, label] = guessPair(names);
    const text = suggestion?.input || input;
    const answer = suggestion?.label || label;
    return text && answer ? starterSql(source.table, text, answer) : undefined;
}

function SqlMode({
    draft,
    sources,
    problem,
    invalid,
    editor,
    mapping,
    onChange,
    onRun,
    onCompletingChange,
}: {
    draft: Draft;
    sources: SourceSummary[];
    problem: SqlProblem | null;
    invalid: boolean;
    editor: RefObject<SqlEditorHandle | null>;
    mapping: MappingState;
    onChange: (draft: Draft) => void;
    onRun: (sql: string) => void;
    onCompletingChange: (open: boolean) => void;
}) {
    useEffect(() => () => onCompletingChange(false), [onCompletingChange]);
    const stats = useSourcesStats(sources.map((item) => item.id)).map((item) => item.data);
    const starter = starterFor(draft, sources, stats);
    const known = recipeSources(sources, stats);
    const current =
        known.find((item) => mentions(draft.sql, item.table)) ??
        known.find((item) => String(item.id) === draft.sources[0]) ??
        known[0];
    const base = draft.sql.trim() ? draft.sql : (starter ?? null);
    return (
        <div className="@container flex min-h-0 flex-1 flex-col gap-3">
            <div className="flex shrink-0 items-center gap-2">
                <ExamplesMenu
                    base={base}
                    others={known.filter((item) => item !== current)}
                    onPick={(sql) => void editor.current?.replace(sql, { format: true })}
                />
                <p className="min-w-0 truncate text-sm text-muted-foreground">
                    Return columns named <span className="font-mono">input</span> and{" "}
                    <span className="font-mono">label</span>
                </p>
                <InfoTip label="About dataset SQL" side="bottom">
                    Versions keep the input, the answer and a split column whose eval rows are
                    always held out. Join, union, filter and clean up with DuckDB SQL. On sources
                    under a million rows the preview runs when you stop typing; on larger ones it
                    runs when you press Run. Cmd/Ctrl+Enter runs it at once, or only the selected
                    part. Hover a column name for its type and values. Queries are read-only and
                    cannot reach other files or the network.
                </InfoTip>
            </div>
            <MappingStatus state={mapping} />
            <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] gap-3 @2xl:grid-cols-[minmax(0,1fr)_14rem] @2xl:grid-rows-[minmax(0,1fr)]">
                <SqlEditor
                    ref={editor}
                    value={draft.sql}
                    onValueChange={(sql) => onChange({ ...draft, sql })}
                    onRun={onRun}
                    schema={editorSchema(sources, stats)}
                    completions={DUCKDB_WORDS}
                    diagnostics={problem?.diagnostics}
                    aria-invalid={invalid}
                    onCompletingChange={onCompletingChange}
                    minLines={8}
                    fill
                    aria-label="SQL"
                    starter={starter}
                    placeholder="SELECT text AS input, category AS label FROM tickets"
                />
                <TableList sources={sources} onInsert={(name) => editor.current?.insert(name)} />
            </div>
        </div>
    );
}

export function QueryEditor({
    draft,
    sources,
    problem,
    invalid,
    cleanupDefaults,
    editor,
    compiled,
    compileError,
    proposal,
    mapping,
    onChange,
    onPick,
    onToSql,
    onRun,
    onCompletingChange,
}: {
    draft: Draft;
    sources: SourceSummary[];
    problem: SqlProblem | null;
    invalid: boolean;
    cleanupDefaults: CleanupDefaults;
    editor: RefObject<SqlEditorHandle | null>;
    compiled: MappingSqlInfo | null;
    compileError: unknown;
    proposal: ProposalActions;
    mapping: MappingState;
    onChange: (draft: Draft) => void;
    onPick: (ids: string[]) => void;
    onToSql: () => void;
    onRun: (sql: string) => void;
    onCompletingChange: (open: boolean) => void;
}) {
    return (
        <div className={`flex min-h-0 min-w-0 flex-1 flex-col ${FORM_ROW_GAP}`}>
            {draft.mode === "sql" ? (
                <SqlMode
                    draft={draft}
                    sources={sources}
                    problem={problem}
                    invalid={invalid}
                    editor={editor}
                    mapping={mapping}
                    onChange={onChange}
                    onRun={onRun}
                    onCompletingChange={onCompletingChange}
                />
            ) : (
                <ColumnsMode
                    draft={draft}
                    sources={sources}
                    cleanupDefaults={cleanupDefaults}
                    compiled={compiled}
                    compileError={compileError}
                    proposal={proposal}
                    onChange={onChange}
                    onPick={onPick}
                    onSwitch={onToSql}
                />
            )}
        </div>
    );
}
