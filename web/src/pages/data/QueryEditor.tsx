import {
    IconAlertCircle,
    IconBook2,
    IconChevronDown,
    IconColumns,
    IconDatabase,
    IconIndentIncrease,
    IconPlayerPlay,
} from "@tabler/icons-react";
import {
    Button,
    DropdownMenu,
    DropdownMenuCheckboxItem,
    DropdownMenuContent,
    DropdownMenuGroup,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuTrigger,
    InfoTip,
    Kbd,
    Popover,
    PopoverContent,
    PopoverTrigger,
    SearchList,
    SplitButton,
    SqlEditor,
    type SqlEditorHandle,
    type SqlSchema,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type ReactNode, type RefObject, useEffect, useState } from "react";
import type { SourceStats, SourceSummary } from "~/api/client";
import type { MappingParsed } from "~/api/mappingQueries";
import { useSourcesStats } from "~/api/queries";
import { count } from "~/lib/format";
import { type SqlProblem, problemText } from "~/lib/sqlError";
import { columnFacts, statsSuggestion } from "./columnFacts";
import type { Draft } from "./draft";
import { DUCKDB_WORDS } from "./duckdbWords";
import { SourceIcon } from "./icons";
import { RECIPES, type RecipeSource, recipeSql } from "./recipes";
import { guessPair, mentions, quoted, starterSql } from "./sql";
import { FORMAT_KEYS, RUN_KEYS } from "./workbenchParts";

export const QUERY_HELP =
    "Pick a source and the columns a model reads and answers with, or write SQL over one or more sources.";

export function Clamp({ text }: { text: unknown }) {
    return (
        <span className="line-clamp-2 max-w-xl whitespace-normal">
            {text === null || text === undefined || text === "" ? "–" : String(text)}
        </span>
    );
}

type MappingState = {
    parsed: MappingParsed | null;
    current: boolean;
    onBack: () => void;
};

function SqlStatus({
    problem,
    formatError,
    mapping,
}: {
    problem: SqlProblem | null;
    formatError: string | null;
    mapping: MappingState;
}) {
    const error = problem
        ? problemText(problem)
        : formatError
          ? `Could not format: ${formatError}`
          : null;
    const parsed = mapping.parsed;
    const unmapped = parsed && !parsed.mapping ? parsed.reason : null;
    if (!error && !unmapped) {
        return null;
    }
    return (
        <output
            aria-live="polite"
            className="flex max-h-28 min-h-9 shrink-0 flex-col justify-center gap-1 overflow-y-auto border-t bg-background px-4 py-2 text-sm"
        >
            {error ? (
                <span className="flex items-start gap-2 text-destructive">
                    <IconAlertCircle className="mt-0.5 size-4 shrink-0" />
                    <span className="min-w-0 break-words whitespace-pre-wrap">{error}</span>
                </span>
            ) : (
                <span className="text-muted-foreground">Auto cannot show this SQL: {unmapped}</span>
            )}
        </output>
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

const PLAIN_NAME = /^[a-z_][a-z0-9_]*$/;

function columnName(name: string): string {
    return PLAIN_NAME.test(name) ? name : quoted(name);
}

type SourceEntry = {
    key: string;
    text: string;
    search: string;
    source: SourceSummary;
    column: { name: string; type: string } | null;
};

function sourceEntries(sources: SourceSummary[]): SourceEntry[] {
    return [...sources]
        .sort((left, right) => left.table.localeCompare(right.table))
        .flatMap((source) => [
            {
                key: String(source.id),
                text: source.table,
                search: [source.table, ...source.columns.map((column) => column.name)].join(" "),
                source,
                column: null,
            },
            ...source.columns.map((column) => ({
                key: `${source.id}.${column.name}`,
                text: columnName(column.name),
                search: `${column.name} ${source.table}`,
                source,
                column,
            })),
        ]);
}

function SourceRow({ entry }: { entry: SourceEntry }) {
    if (entry.column) {
        return (
            <span className="flex min-w-0 flex-1 items-center gap-2 pl-6">
                <IconColumns className="size-4 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate font-mono">{entry.column.name}</span>
                <span className="shrink-0 font-mono text-sm text-muted-foreground">
                    {entry.column.type.toLowerCase()}
                </span>
            </span>
        );
    }
    const { source } = entry;
    return (
        <span className="flex min-w-0 flex-1 items-center gap-2">
            <SourceIcon source={source} className="size-4 shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate font-mono font-medium">{source.table}</span>
            {source.rows !== null && (
                <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                    {`${count(source.rows)} ${source.rows === 1 ? "row" : "rows"}`}
                </span>
            )}
        </span>
    );
}

function SourcesMenu({
    sources,
    onInsert,
}: {
    sources: SourceSummary[];
    onInsert: (text: string) => void;
}) {
    const [open, setOpen] = useState(false);
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <Button variant="outline">
                    <IconDatabase />
                    Sources
                    <IconChevronDown />
                </Button>
            </PopoverTrigger>
            <PopoverContent side="bottom" align="start" className="flex w-96 flex-col gap-2 p-3">
                <p className="text-sm text-muted-foreground">
                    Insert a table or column name at the cursor
                </p>
                <SearchList
                    items={sourceEntries(sources)}
                    itemKey={(entry) => entry.key}
                    itemText={(entry) => entry.search}
                    renderItem={(entry) => <SourceRow entry={entry} />}
                    onPick={(entry) => {
                        setOpen(false);
                        onInsert(entry.text);
                    }}
                    label="Search sources and columns"
                    placeholder="Search sources and columns"
                    empty={sources.length === 0 ? "No sources yet." : "Nothing matches."}
                    listClassName="max-h-80"
                />
            </PopoverContent>
        </Popover>
    );
}

function ExamplesMenu({
    base,
    others,
    onReplace,
}: {
    base: string | null;
    others: RecipeSource[];
    onReplace: (sql: string) => void;
}) {
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline" disabled={base === null}>
                    <IconBook2 />
                    Examples
                    <IconChevronDown />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent side="bottom" align="start" className="w-80">
                <DropdownMenuGroup>
                    <DropdownMenuLabel>Replace the query with</DropdownMenuLabel>
                    {RECIPES.map((recipe) => {
                        const sql = base === null ? null : recipeSql(recipe, base, others);
                        const Icon = recipe.icon;
                        return (
                            <DropdownMenuItem
                                key={recipe.key}
                                disabled={sql === null}
                                onSelect={() => sql && onReplace(sql)}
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
                </DropdownMenuGroup>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function SqlHelp() {
    return (
        <div className="flex flex-col gap-2 py-1">
            <p className="font-medium">Dataset SQL</p>
            <ul className="flex list-disc flex-col gap-1 pl-4">
                <li>
                    Return <code className="font-mono">input</code> and{" "}
                    <code className="font-mono">label</code>, or a{" "}
                    <code className="font-mono">messages</code> column of chat turns.
                </li>
                <li>
                    A <code className="font-mono">split</code> of{" "}
                    <code className="font-mono">eval</code> keeps the row out of training.
                </li>
                <li>{RUN_KEYS} runs the query, or only the selected part.</li>
                <li>Read-only DuckDB: no files, no network.</li>
            </ul>
        </div>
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

function useSqlBase(draft: Draft, sources: SourceSummary[]) {
    const stats = useSourcesStats(sources.map((item) => item.id)).map((item) => item.data);
    const starter = starterFor(draft, sources, stats);
    const known = recipeSources(sources, stats);
    const current =
        known.find((item) => mentions(draft.sql, item.table)) ??
        known.find((item) => String(item.id) === draft.sources[0]) ??
        known[0];
    const base = draft.sql.trim() ? draft.sql : (starter ?? null);
    return { stats, starter, base, others: known.filter((item) => item !== current) };
}

export function SqlInsertControls({
    draft,
    sources,
    editor,
}: {
    draft: Draft;
    sources: SourceSummary[];
    editor: RefObject<SqlEditorHandle | null>;
}) {
    const { base, others } = useSqlBase(draft, sources);
    return (
        <>
            <SourcesMenu sources={sources} onInsert={(text) => editor.current?.insert(text)} />
            <ExamplesMenu
                base={base}
                others={others}
                onReplace={(sql) => void editor.current?.replace(sql, { format: true })}
            />
        </>
    );
}

export function SqlHelpTip() {
    return (
        <InfoTip label="About dataset SQL" side="bottom" align="start">
            <SqlHelp />
        </InfoTip>
    );
}

export function SqlRunControls({
    editor,
    canRun,
    autoRun,
    onRunAll,
    onAutoRun,
}: {
    editor: RefObject<SqlEditorHandle | null>;
    canRun: boolean;
    autoRun: boolean;
    onRunAll: () => void;
    onAutoRun: (on: boolean) => void;
}) {
    return (
        <>
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        variant="ghost"
                        onMouseDown={(event) => event.preventDefault()}
                        onClick={() => editor.current?.format()}
                    >
                        <IconIndentIncrease />
                        Format
                    </Button>
                </TooltipTrigger>
                <TooltipContent>
                    Format the query <Kbd>{FORMAT_KEYS}</Kbd>
                </TooltipContent>
            </Tooltip>
            <SplitButton
                disabled={!canRun}
                onClick={onRunAll}
                menuLabel="Run options"
                tip={
                    <>
                        Run the query <Kbd>{RUN_KEYS}</Kbd>
                    </>
                }
                menu={
                    <DropdownMenuCheckboxItem
                        checked={autoRun}
                        onCheckedChange={(on) => onAutoRun(Boolean(on))}
                    >
                        <span className="flex flex-col">
                            <span>Auto-run</span>
                            <span className="text-sm text-muted-foreground">
                                Run each time you stop typing
                            </span>
                        </span>
                    </DropdownMenuCheckboxItem>
                }
            >
                <IconPlayerPlay />
                Run
            </SplitButton>
        </>
    );
}

export function SqlStep({
    draft,
    sources,
    problem,
    invalid,
    editor,
    mapping,
    notice,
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
    notice: ReactNode;
    onChange: (draft: Draft) => void;
    onRun: (sql: string) => void;
    onCompletingChange: (open: boolean) => void;
}) {
    useEffect(() => () => onCompletingChange(false), [onCompletingChange]);
    const [formatError, setFormatError] = useState<string | null>(null);
    const { stats, starter } = useSqlBase(draft, sources);
    return (
        <div className="flex min-h-0 flex-1 flex-col">
            {notice && <div className="shrink-0 border-b px-4 py-3">{notice}</div>}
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
                footer={false}
                onFormatError={setFormatError}
                className="rounded-none border-0 focus-within:ring-0"
                aria-label="SQL"
                starter={starter}
                placeholder="SELECT text AS input, category AS label FROM tickets"
            />
            <SqlStatus
                problem={invalid ? problem : null}
                formatError={formatError}
                mapping={problem ? { ...mapping, parsed: null } : mapping}
            />
        </div>
    );
}
