import {
    IconArrowLeft,
    IconDeviceFloppy,
    IconPlayerPlay,
    IconPlus,
    IconX,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useBlocker, useRouter } from "@tanstack/react-router";
import {
    Button,
    ConfirmDialog,
    Input,
    Kbd,
    Link,
    type SqlEditorHandle,
    StatusDot,
    Tabs,
    TabsContent,
    TabsList,
    TabsTrigger,
    Textarea,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type DatasetSummary, type SourceSummary, api, unwrap } from "~/api/client";
import { useDataSettings } from "~/api/dataQueries";
import { fetchCompiled, proposalOf, useCompiled, useParsed } from "~/api/mappingQueries";
import { FORM_ROW_GAP, FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { TAGS_HINT, editableTags } from "~/components/Tags";
import { sqlProblem } from "~/lib/sqlError";
import { useResizableWidth } from "~/lib/useResizableWidth";
import { splitTags } from "../models/dialogs";
import { useDatasetRefresh } from "./DatasetDetail";
import { type Fix, type FixContext, type Limits, limitsOf } from "./QualityTab";
import { QueryEditor } from "./QueryEditor";
import {
    AUTO_RUN_ROWS,
    type Focus,
    type PreviewView,
    QueryPreviewPanel,
    type QueryShape,
    useLivePreview,
    useSettled,
} from "./QueryPreview";
import { SampleOffer, useOverLimit } from "./SampleOffer";
import {
    type ColumnSwap,
    SchemaChangeNote,
    type SchemaCheck,
    useDebouncedJson,
    useSchemaCheck,
} from "./SchemaChange";
import { StepsForm, patternsProblem } from "./StepsForm";
import {
    DATASETS_GROUP,
    type FolderIndex,
    type ItemRef,
    datasetHref,
    datasetNameProblem,
    datasetsIn,
    folderPath,
    freeDatasetName,
    itemHref,
    sourceRef,
} from "./catalogue";
import { affectedStep, wrappedSql } from "./cleanup";
import {
    type Draft,
    EMPTY_DRAFT,
    type MappingBody,
    chosenSources,
    compilingOf,
    draftBody,
    parsedDraft,
    pickedDraft,
    previewSql,
    proposedDraft,
    sameDraft,
    savedDraft,
    sqlDraft,
    withColumnRole,
} from "./draft";
import { EMPTY_MAPPING, compilable, complete, renamedMapping, shapeOf } from "./mapping";
import { type Described, ResizeHandle, useDataRefresh } from "./parts";
import { defaultName, mentions, sharedColumns, unionSql } from "./sql";
import { NO_STEPS, type Steps, cleanSteps, sameSteps, stepsOf } from "./steps";

const QUERY_WIDTH = { key: "minibrain.data.editorQueryWidth", initial: null, min: 416, max: 2400 };

type Details = { name: string; description: string; tags: string };

type Saving = { details: Described; body: MappingBody | null };

function detailsOf(item: Described): Details {
    return { name: item.name, description: item.description, tags: editableTags(item.tags) };
}

function described(details: Details): Described {
    return {
        name: details.name.trim(),
        description: details.description.trim(),
        tags: splitTags(details.tags),
    };
}

const SYSTEM_TAG = "minibrain:";
const TAG_CHARS = 64;
const MAX_TAGS = 20;

function normalTag(tag: string): string {
    const text = tag.split(/\s+/).filter(Boolean).join(" ");
    const colon = text.indexOf(":");
    if (colon < 0) {
        return text;
    }
    return `${text.slice(0, colon).trim().toLowerCase()}:${text.slice(colon + 1).trim()}`;
}

function tagsProblem(text: string): string | null {
    const tags = splitTags(text).map(normalTag).filter(Boolean);
    for (const tag of tags) {
        if (tag.toLowerCase().startsWith(SYSTEM_TAG)) {
            return `Tags starting with ${SYSTEM_TAG} are set by minibrain`;
        }
        if (tag.length > TAG_CHARS) {
            return `A tag can be at most ${TAG_CHARS} characters`;
        }
        if (tag.startsWith(":") || tag.endsWith(":")) {
            return `A key:value tag needs both a key and a value: ${tag}`;
        }
    }
    const distinct = new Set(tags.map((tag) => tag.toLowerCase()));
    return distinct.size > MAX_TAGS ? `At most ${MAX_TAGS} tags` : null;
}

function sameDetails(left: Details, right: Details): boolean {
    const [a, b] = [described(left), described(right)];
    return a.name === b.name && a.description === b.description && a.tags.join() === b.tags.join();
}

const RUN_KEYS =
    typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.userAgent)
        ? "⌘↵"
        : "Ctrl+↵";

function queriedSources(
    draft: Draft,
    sources: SourceSummary[],
    alias: SourceSummary | null,
): SourceSummary[] {
    if (draft.mode === "columns") {
        return chosenSources(draft, sources);
    }
    const named = sources.filter((source) => mentions(draft.sql, source.table));
    return alias && !named.includes(alias) && mentions(draft.sql, "source")
        ? [...named, alias]
        : named;
}

function rowsToRead(found: SourceSummary[]): number | null {
    let total = 0;
    for (const source of found) {
        if (source.rows === null || source.rows === undefined) {
            return null;
        }
        total += source.rows;
    }
    return total;
}

function schemaCheckOf(draft: Draft, sources: SourceSummary[]): SchemaCheck | null {
    if (draft.mode === "sql") {
        const sql = draft.sql.trim();
        return sql ? { sql } : null;
    }
    const ids = chosenSources(draft, sources).map((item) => item.id);
    return ids.length > 0 ? { source_ids: ids, mapping: compilable(draft.mapping) } : null;
}

function waitingText(settled: string | null, stale: boolean): string | null {
    if (!stale) {
        return null;
    }
    return settled === null
        ? "Large sources: press Run to preview"
        : "Changed since the last run: press Run to update";
}

function useRunKey(run: () => void) {
    const latest = useRef(run);
    latest.current = run;
    useEffect(() => {
        const onKey = (event: KeyboardEvent) => {
            if (
                event.key !== "Enter" ||
                !(event.metaKey || event.ctrlKey) ||
                event.defaultPrevented
            ) {
                return;
            }
            event.preventDefault();
            latest.current();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, []);
}

type Fixed = { done: string; before: number; live: string | null };

type Focusing = { focus: Focus; on: string };

function fixContext(shape: QueryShape | undefined, limits: Limits | null): FixContext {
    const quality = shape?.quality;
    const usable = quality ? quality.rows - quality.empty : 0;
    const average = quality && quality.labels > 0 ? Math.ceil(usable / quality.labels) : 0;
    return {
        limits,
        perLabel: Math.max(limits?.minLabelRows ?? 1, average, 1),
        rare: Boolean(quality && limits && quality.smallest_label < limits.minLabelRows),
    };
}

function focusedSql(focus: Focus | null, settled: string | null, limits: Limits | null) {
    if (!focus || !settled || !limits) {
        return null;
    }
    const step = affectedStep(focus.check, limits, focus.majority);
    return step ? wrappedSql(settled, step) : null;
}

function useLeaveGuard(dirty: boolean) {
    const leaving = useRef(false);
    const blocks = () => dirty && !leaving.current;
    const blocker = useBlocker({
        shouldBlockFn: blocks,
        enableBeforeUnload: blocks,
        withResolver: true,
    });
    const dialog = (
        <ConfirmDialog
            open={blocker.status === "blocked"}
            onOpenChange={(open) => {
                if (!open) {
                    blocker.reset?.();
                }
            }}
            title="Leave without saving?"
            description="The changes you made here are not saved."
            confirmLabel="Leave"
            destructive
            onConfirm={() => blocker.proceed?.()}
        />
    );
    return {
        dialog,
        release: () => {
            leaving.current = true;
        },
    };
}

function useFocusWithin(focus: boolean) {
    const box = useRef<HTMLElement>(null);
    useEffect(() => {
        if (!focus) {
            return;
        }
        let tries = 0;
        const timer = window.setInterval(() => {
            const target = box.current?.querySelector<HTMLElement>(
                "[contenteditable='true'], #dataset-source",
            );
            tries += 1;
            if (target || tries > 40) {
                window.clearInterval(timer);
                box.current?.scrollIntoView({ block: "start" });
                target?.focus();
            }
        }, 50);
        return () => window.clearInterval(timer);
    }, [focus]);
    return box;
}

function DetailsForm({
    details,
    note,
    problem,
    onChange,
}: {
    details: Details;
    note: ReactNode;
    problem: string | null;
    onChange: (details: Details) => void;
}) {
    return (
        <div className={`flex flex-col ${FORM_ROW_GAP}`}>
            <p className="text-sm text-muted-foreground">{note}</p>
            <FormRows labels="narrow">
                <FormRow id="dataset-description" label="Description" align="start">
                    <FormControl width="wide">
                        <Textarea
                            id="dataset-description"
                            value={details.description}
                            maxLength={1000}
                            rows={4}
                            onChange={(event) =>
                                onChange({ ...details, description: event.target.value })
                            }
                        />
                    </FormControl>
                </FormRow>
                <FormRow id="dataset-tags" label="Tags" tip={TAGS_HINT} align="start">
                    <FormControl width="wide">
                        <Input
                            id="dataset-tags"
                            aria-invalid={problem ? true : undefined}
                            aria-describedby={problem ? "dataset-tags-problem" : undefined}
                            value={details.tags}
                            onChange={(event) => onChange({ ...details, tags: event.target.value })}
                        />
                        {problem && (
                            <span id="dataset-tags-problem" className="text-sm text-destructive">
                                {problem}
                            </span>
                        )}
                    </FormControl>
                </FormRow>
            </FormRows>
        </div>
    );
}

function TitleField({
    name,
    placeholder,
    problem,
    onChange,
}: {
    name: string;
    placeholder: string;
    problem: string | null;
    onChange: (name: string) => void;
}) {
    return (
        <span className="flex min-w-32 max-w-[32rem] flex-1 items-center gap-2">
            <Input
                id="dataset-name"
                aria-label="Dataset name"
                value={name}
                maxLength={80}
                placeholder={placeholder}
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? "dataset-name-problem" : undefined}
                onChange={(event) => onChange(event.target.value)}
                className="min-w-0 flex-1 border-transparent bg-transparent text-lg font-semibold hover:border-input focus-visible:border-ring"
            />
            {problem && (
                <span
                    id="dataset-name-problem"
                    className="max-w-48 shrink-0 truncate text-sm text-destructive"
                    title={problem}
                >
                    {problem}
                </span>
            )}
        </span>
    );
}

type Stage = "query" | "steps" | "details";

function StageMark({ problem, count }: { problem: string | null; count: number }) {
    if (problem) {
        return <StatusDot tone="destructive" size="sm" label={problem} />;
    }
    return count > 0 ? (
        <span className="text-sm text-muted-foreground tabular-nums">{count}</span>
    ) : null;
}

function StageTabs({
    steps,
    stepsProblem,
    details,
    detailsProblem,
}: {
    steps: Steps;
    stepsProblem: string | null;
    details: Details;
    detailsProblem: string | null;
}) {
    const picked = steps.steps.length + (steps.recognisers.length > 0 ? 1 : 0);
    const filled = [details.description.trim() !== "", details.tags.trim() !== ""].filter(
        Boolean,
    ).length;
    return (
        <div className="flex h-10 shrink-0 items-end border-b px-3">
            <TabsList variant="line" size="sm" aria-label="Dataset sections" className="h-9">
                <TabsTrigger value="query">Query</TabsTrigger>
                <TabsTrigger value="steps">
                    Steps
                    <StageMark problem={stepsProblem} count={picked} />
                </TabsTrigger>
                <TabsTrigger value="details">
                    Details
                    <StageMark problem={detailsProblem} count={filled} />
                </TabsTrigger>
            </TabsList>
        </div>
    );
}

function DatasetWorkbench({
    title,
    detail,
    dataset,
    alias = null,
    initialDraft,
    initialDetails,
    initialSteps = NO_STEPS,
    models = [],
    creating,
    nameProblem,
    focusQuery = false,
    sources,
    saveLabel,
    backHref,
    onSave,
}: {
    title: string;
    detail: ReactNode;
    dataset: string | null;
    alias?: SourceSummary | null;
    initialDraft: Draft;
    initialDetails: Details;
    initialSteps?: Steps;
    models?: { slug: string; name: string }[];
    creating: boolean;
    nameProblem: (name: string) => string | null;
    focusQuery?: boolean;
    sources: SourceSummary[];
    saveLabel: string;
    backHref: string;
    onSave: (saving: Saving) => Promise<string>;
}) {
    const router = useRouter();
    const [draft, setDraftState] = useState(initialDraft);
    const [baseline, setBaseline] = useState(initialDraft);
    const [details, setDetailsState] = useState(initialDetails);
    const [steps, setStepsState] = useState(initialSteps);
    const [stage, setStage] = useState<Stage>("query");
    const [previewView, setPreviewView] = useState<PreviewView>("records");
    const settings = useDataSettings().data;
    const limits = limitsOf(settings);
    const stepsProblem = patternsProblem(steps.recognisers);
    const checkedPatterns = stepsProblem ? [] : steps.recognisers;
    const sqlEditor = useRef<SqlEditorHandle>(null);
    const client = useQueryClient();
    const compiling = compilingOf(draft, sources);
    const { compiled, error: compileError } = useCompiled(compiling);
    const parsing = useParsed(draft.sql, dataset, draft.mode === "sql");
    const [discarding, setDiscarding] = useState(false);
    const live = previewSql(draft, sources, compiled);
    const reading = rowsToRead(queriedSources(draft, sources, alias));
    const auto = reading !== null && reading < AUTO_RUN_ROWS;
    const [completing, setCompleting] = useState(false);
    const { settled, stale, pausing, runNow } = useSettled(
        live,
        draft.mode === "columns",
        auto,
        completing,
    );
    const [focusing, setFocus] = useState<Focusing | null>(null);
    const focus = focusing && focusing.on === settled ? focusing.focus : null;
    const [fixed, setFixed] = useState<Fixed | null>(null);
    const applying = useRef(false);
    const preview = useLivePreview(
        settled,
        dataset,
        focusedSql(focus, settled, limits),
        checkedPatterns,
    );
    const waiting = pausing ? "Waiting for you to finish typing" : waitingText(settled, stale);
    const check = schemaCheckOf(draft, sources);
    const checked = useDebouncedJson(check);
    const schema = useSchemaCheck(dataset, checked);
    const schemaChange = dataset ? (schema.data ?? null) : null;
    const schemaFresh =
        !schema.isPlaceholderData && JSON.stringify(check) === JSON.stringify(checked);
    const context = fixContext(preview.counted, limits);
    const effect =
        fixed && fixed.live === live
            ? {
                  done: fixed.done,
                  before: fixed.before,
                  after: settled === fixed.live && preview.counted ? preview.counted.rows : null,
              }
            : null;
    const fixReady = live !== null && live === settled && Boolean(preview.counted);
    const applyFix = async (fix: Fix) => {
        const before = preview.counted?.rows;
        if (before === undefined || !fixReady || applying.current) {
            return;
        }
        applying.current = true;
        setFocus(null);
        let next: string | null = null;
        try {
            if (draft.mode === "columns") {
                const changed = { ...draft, cleanup: { ...draft.cleanup, ...fix.cleanup } };
                setDraft(changed);
                const info = await fetchCompiled(client, compilingOf(changed, sources));
                next = info.preview_sql;
            } else {
                const text = await sqlEditor.current?.replace(wrappedSql(draft.sql, fix.step), {
                    format: true,
                });
                next = text?.trim() || null;
            }
        } finally {
            applying.current = false;
        }
        setFixed({ done: fix.done, before, live: next });
        if (!auto && next) {
            runNow(next);
        }
    };
    const swapColumn = async (swap: ColumnSwap) => {
        if (draft.mode === "columns") {
            setDraft({
                ...draft,
                mapping: renamedMapping(draft.mapping, swap.column, swap.replacement),
            });
            return;
        }
        if (!swap.sql) {
            return;
        }
        const text = await sqlEditor.current?.replace(swap.sql);
        if (text === undefined) {
            setDraft({ ...draft, sql: swap.sql });
        }
    };
    const run = () => {
        if (live === null) {
            return;
        }
        if (live === settled) {
            preview.rerun();
        } else {
            runNow(live);
        }
    };
    useRunKey(run);
    const stepsChanged = !sameSteps(steps, initialSteps);
    const queryChanged = creating || stepsChanged || !sameDraft(draft, initialDraft);
    const detailsChanged = !sameDetails(details, initialDetails);
    const guard = useLeaveGuard(detailsChanged || stepsChanged || !sameDraft(draft, baseline));
    const queryBox = useFocusWithin(focusQuery);
    const split = useResizableWidth(QUERY_WIDTH);
    const save = useMutation({
        mutationFn: onSave,
        onSuccess: (slug) => {
            guard.release();
            router.history.push(datasetHref(slug));
        },
    });
    const freshen = () => {
        if (!save.isPending) {
            save.reset();
        }
    };
    function setDraft(next: Draft) {
        setDraftState(next);
        freshen();
    }
    const setDetails = (next: Details) => {
        setDetailsState(next);
        freshen();
    };
    const setSteps = (next: Steps) => {
        setStepsState(next);
        freshen();
    };
    const latest = useRef({ draft, baseline });
    latest.current = { draft, baseline };
    const proposing = useRef(0);
    const [proposeBusy, setProposeBusy] = useState(false);
    const [proposeError, setProposeError] = useState<unknown>(null);
    const propose = async (from: Draft, preset: string | null) => {
        const ids = chosenSources(from, sources).map((item) => item.id);
        if (ids.length === 0) {
            return;
        }
        proposing.current += 1;
        const token = proposing.current;
        setProposeBusy(true);
        setProposeError(null);
        try {
            const found = await proposalOf(ids, preset);
            const now = latest.current;
            if (token !== proposing.current || now.draft.sources.join() !== from.sources.join()) {
                return;
            }
            const next = proposedDraft(now.draft, preset, found);
            if (sameDraft(now.draft, now.baseline)) {
                setBaseline(next);
            }
            setDraftState(next);
        } catch (error) {
            setProposeError(error);
        } finally {
            if (token === proposing.current) {
                setProposeBusy(false);
            }
        }
    };
    const proposeFirst = useRef(propose);
    proposeFirst.current = propose;
    useEffect(() => {
        const first = latest.current.draft;
        if (creating && first.mode === "columns" && !complete(first.mapping)) {
            void proposeFirst.current(first, null);
        }
    }, [creating]);
    const pickSources = (ids: string[]) => {
        const next: Draft = { ...draft, sources: ids, mapping: EMPTY_MAPPING, proposed: null };
        setDraft(next);
        void propose(next, draft.proposed?.preset ?? null);
    };
    const proposal = {
        busy: proposeBusy,
        error: proposeError,
        onPropose: (preset: string | null) => void propose(draft, preset),
        onAccept: () => setDraft({ ...draft, proposed: null }),
        onRestore: () =>
            draft.proposed &&
            setDraft({
                ...draft,
                mapping: {
                    ...draft.proposed.mapping,
                    filters: draft.mapping.filters,
                    skip_empty: draft.mapping.skip_empty,
                },
            }),
        onDismiss: () => setDraft({ ...draft, proposed: null }),
    };
    const toSql = () => setDraft(sqlDraft(draft, compiled?.sql ?? null));
    const parsedMapping = parsing.current ? (parsing.parsed?.mapping ?? null) : null;
    const backToColumns = () => {
        if (parsing.parsed && parsedMapping) {
            setDraft(parsedDraft(draft, parsing.parsed));
        }
    };
    const switchMode = (next: string) => {
        if (next === draft.mode) {
            return;
        }
        if (next === "sql") {
            toSql();
            return;
        }
        if (parsedMapping) {
            backToColumns();
            return;
        }
        const untouched = compiled !== null && draft.sql.trim() === compiled.sql.trim();
        if (!draft.sql.trim() || untouched) {
            setDraft({ ...draft, mode: "columns" });
            return;
        }
        setDiscarding(true);
    };
    const over = useOverLimit(save.error, save.isPending && Boolean(save.variables?.body?.sample));
    const drafted = queryChanged ? draftBody(draft, sources) : null;
    const cleaned = cleanSteps(steps);
    const body = drafted
        ? { ...drafted, steps: cleaned.steps, recognisers: cleaned.recognisers }
        : null;
    const problem = details.name.trim() ? nameProblem(details.name) : null;
    const tagProblem = tagsProblem(details.tags);
    const current = live !== null && live === settled;
    const missing = queryChanged && current && preview.missing.length > 0;
    const lostColumn = queryChanged && Boolean(schemaChange?.blocking);
    const ready =
        (detailsChanged || queryChanged) &&
        (!queryChanged || body !== null) &&
        (creating || details.name.trim() !== "") &&
        !missing &&
        !lostColumn &&
        problem === null &&
        tagProblem === null &&
        stepsProblem === null;
    const runProblem = sqlProblem(preview.error, preview.sql ?? undefined, draft.sql);
    const saveProblem = over
        ? null
        : sqlProblem(save.error, save.variables?.body?.sql ?? undefined, draft.sql);
    const header = (
        <header className="flex h-14 shrink-0 items-center gap-3 border-b px-4">
            <nav aria-label="Breadcrumb" className="flex shrink-0 items-center gap-1">
                <Tooltip>
                    <TooltipTrigger asChild>
                        <Button
                            variant="ghost"
                            size="icon-sm"
                            aria-label="Back"
                            onClick={() => router.history.push(backHref)}
                        >
                            <IconArrowLeft />
                        </Button>
                    </TooltipTrigger>
                    <TooltipContent>Back</TooltipContent>
                </Tooltip>
                <Link
                    href={itemHref(DATASETS_GROUP)}
                    className="text-muted-foreground hover:text-foreground"
                >
                    Data
                </Link>
                <span aria-hidden="true" className="text-muted-foreground">
                    /
                </span>
            </nav>
            <TitleField
                name={details.name}
                placeholder={title}
                problem={problem}
                onChange={(name) => setDetails({ ...details, name })}
            />
            <div className="ml-auto flex shrink-0 items-center gap-2">
                <Button variant="outline" disabled={live === null} onClick={run}>
                    <IconPlayerPlay />
                    Run
                    <Kbd>{RUN_KEYS}</Kbd>
                </Button>
                <Button variant="outline" onClick={() => router.history.push(backHref)}>
                    <IconX />
                    Cancel
                </Button>
                <Button
                    className="tabular-nums"
                    disabled={!ready}
                    loading={save.isPending}
                    onClick={() => save.mutate({ details: described(details), body })}
                >
                    {creating ? <IconPlus /> : <IconDeviceFloppy />}
                    {saveLabel}
                </Button>
            </div>
        </header>
    );
    return (
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            {header}
            <div className="flex min-h-0 flex-1">
                <section
                    ref={queryBox}
                    aria-label="Dataset"
                    className={cn(
                        "relative flex min-h-0 max-w-[calc(100%-26rem)] min-w-[26rem] shrink-0 flex-col border-r",
                        split.width === null && "w-1/2",
                    )}
                    style={split.width === null ? undefined : { width: split.width }}
                >
                    <Tabs
                        value={stage}
                        onValueChange={(next) => setStage(next as Stage)}
                        className="min-h-0 flex-1 gap-0"
                    >
                        <StageTabs
                            steps={steps}
                            stepsProblem={stepsProblem}
                            details={details}
                            detailsProblem={tagProblem}
                        />
                        {schemaChange && (
                            <div className="shrink-0 border-b px-6 py-4">
                                <SchemaChangeNote
                                    change={schemaChange}
                                    onSwap={
                                        schemaFresh ? (swap) => void swapColumn(swap) : undefined
                                    }
                                />
                            </div>
                        )}
                        <TabsContent
                            value="query"
                            keepMounted
                            className={cn(
                                "flex min-h-0 flex-col p-6",
                                draft.mode === "columns" && "overflow-y-auto",
                            )}
                        >
                            <QueryEditor
                                draft={draft}
                                sources={sources}
                                problem={draft.mode === "sql" ? (runProblem ?? saveProblem) : null}
                                invalid={
                                    draft.mode === "sql" && !runProblem && saveProblem !== null
                                }
                                onCompletingChange={setCompleting}
                                cleanupDefaults={{
                                    rare: limits?.minLabelRows ?? 10,
                                    maxTokens: limits?.longTokens ?? 2048,
                                    perLabel: context.perLabel,
                                }}
                                editor={sqlEditor}
                                compiled={compiled}
                                compileError={compileError}
                                proposal={proposal}
                                mapping={{
                                    parsed: parsing.parsed,
                                    current: parsing.current,
                                    onBack: backToColumns,
                                }}
                                onChange={setDraft}
                                onMode={switchMode}
                                onPick={pickSources}
                                onToSql={toSql}
                                onRun={(text) => runNow(text, live)}
                            />
                        </TabsContent>
                        <TabsContent
                            value="steps"
                            className={`flex min-h-0 flex-col overflow-y-auto p-6 ${FORM_ROW_GAP}`}
                        >
                            <p className="text-sm text-muted-foreground">
                                Built-in steps run on the query's rows, in this order, when a
                                version is saved.{" "}
                                <Button
                                    variant="link"
                                    size="sm"
                                    className="h-auto p-0 text-sm"
                                    onClick={() => setPreviewView("example")}
                                >
                                    Transcripts
                                </Button>{" "}
                                shows what they do to the first rows.
                            </p>
                            <StepsForm
                                value={steps}
                                namesModel={settings?.names_model}
                                onChange={setSteps}
                            />
                        </TabsContent>
                        <TabsContent value="details" className="min-h-0 overflow-y-auto p-6">
                            <DetailsForm
                                details={details}
                                note={detail}
                                problem={tagProblem}
                                onChange={setDetails}
                            />
                        </TabsContent>
                    </Tabs>
                    {over && body ? (
                        <div className="shrink-0 border-t px-6 py-4">
                            <SampleOffer
                                total={over.total_rows}
                                limit={over.row_limit}
                                seed={save.variables?.body?.sample?.seed}
                                pending={save.isPending}
                                onTake={(sample) =>
                                    save.mutate({
                                        details: described(details),
                                        body: { ...body, sample },
                                    })
                                }
                            />
                        </div>
                    ) : (
                        saveProblem && (
                            <div className="shrink-0 border-t px-6 py-3">
                                <ErrorLine error={saveProblem.message} />
                            </div>
                        )
                    )}
                    <ResizeHandle label="Dataset" width={split} />
                </section>
                <QueryPreviewPanel
                    preview={preview}
                    view={previewView}
                    onView={setPreviewView}
                    waiting={waiting}
                    idle={
                        draft.mode === "sql"
                            ? "Write a query to see its rows."
                            : "Pick a source to see its rows."
                    }
                    pickable={
                        draft.mode === "columns" && shapeOf(draft.mapping) === "pair"
                            ? sharedColumns(chosenSources(draft, sources))
                            : undefined
                    }
                    onPick={(column, role) =>
                        setDraft(
                            withColumnRole(
                                draft,
                                sources,
                                column,
                                role === "label" ? "answer" : "input",
                            ),
                        )
                    }
                    quality={{
                        dataset,
                        context,
                        effect,
                        focus,
                        canFix: draft.mode === "columns" || Boolean(draft.sql.trim()),
                        fixReady,
                        onShowRows: (check) =>
                            settled &&
                            setFocus({
                                on: settled,
                                focus: {
                                    check: check.check,
                                    title: check.title,
                                    majority:
                                        check.check === "balance" && !context.rare
                                            ? (check.table[0]?.[0] ?? null)
                                            : null,
                                },
                            }),
                        onShowAll: () => setFocus(null),
                        onFix: (fix) => void applyFix(fix),
                    }}
                    transcripts={{
                        dataset,
                        steps: { ...steps, recognisers: checkedPatterns },
                        models,
                    }}
                />
            </div>
            <ConfirmDialog
                open={discarding}
                onOpenChange={setDiscarding}
                title="Go back to picked columns?"
                description={`Columns cannot show this SQL${
                    parsing.parsed?.reason ? `: ${parsing.parsed.reason}` : ""
                }. The columns come back as you last picked them, and the SQL you wrote is dropped.`}
                confirmLabel="Pick columns"
                destructive
                onConfirm={() => setDraft({ ...draft, mode: "columns" })}
            />
            {guard.dialog}
        </div>
    );
}

function prefilledDraft(picked: SourceSummary[]): Draft {
    if (picked.length === 0) {
        return EMPTY_DRAFT;
    }
    if (picked.length === 1 || sharedColumns(picked).length > 0) {
        return pickedDraft(picked);
    }
    return { ...EMPTY_DRAFT, mode: "sql", sql: unionSql(picked) };
}

function backFrom(picked: SourceSummary[], folder: number | null): ItemRef {
    if (folder !== null) {
        return { kind: "folder", id: folder };
    }
    return picked.length === 1 ? sourceRef(picked[0]) : DATASETS_GROUP;
}

const NEW_DATASET_HELP = "Creating the dataset saves version 1 of its rows.";

function patchDetails(slug: string, details: Described) {
    return unwrap(api.PATCH("/api/datasets/{slug}", { params: { path: { slug } }, body: details }));
}

export function NewDatasetPage({
    sources,
    datasets,
    index,
    prefill,
}: {
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    index: FolderIndex;
    prefill: { sources: number[]; folder: number | null; focus: string | null };
}) {
    const refresh = useDataRefresh();
    const picked = prefill.sources.flatMap((id) => sources.filter((source) => source.id === id));
    const folder =
        prefill.folder !== null && index.byId.has(prefill.folder) ? prefill.folder : null;
    const siblings = datasetsIn(datasets, folder);
    const [initialDraft] = useState(() => prefilledDraft(picked));
    const [initialDetails] = useState(() => {
        const suggested = defaultName(picked);
        return {
            name: suggested ? freeDatasetName(siblings, suggested) : "",
            description: "",
            tags: "",
        };
    });
    return (
        <DatasetWorkbench
            title="New dataset"
            detail={
                folder === null
                    ? NEW_DATASET_HELP
                    : `In ${folderPath(index, folder)}. ${NEW_DATASET_HELP}`
            }
            dataset={null}
            creating
            initialDraft={initialDraft}
            initialDetails={initialDetails}
            nameProblem={(name) => datasetNameProblem(siblings, name)}
            sources={sources}
            saveLabel="Create dataset"
            backHref={itemHref(backFrom(picked, folder))}
            onSave={async ({ details, body }) => {
                const name = details.name || freeDatasetName(siblings, "New dataset");
                const created = await unwrap(
                    api.POST("/api/datasets", {
                        body: {
                            name,
                            folder_id: folder,
                            description: details.description || null,
                            tags: details.tags,
                            ...body,
                        },
                    }),
                );
                await refresh();
                return created.slug;
            }}
        />
    );
}

export function EditDatasetPage({
    dataset,
    sources,
    index,
    focusQuery,
}: {
    dataset: DatasetSummary;
    sources: SourceSummary[];
    index: FolderIndex;
    focusQuery: boolean;
}) {
    const refresh = useDatasetRefresh(dataset.slug);
    const [initialDraft] = useState(() =>
        savedDraft(
            dataset.mapping,
            dataset.mode,
            dataset.sources.map((source) => source.id),
            sources,
        ),
    );
    const [initialDetails] = useState(() => detailsOf(dataset));
    const [initialSteps] = useState(() => stepsOf(dataset));
    const siblings = index.datasets.get(dataset.folder_id ?? null) ?? [];
    const path = { params: { path: { slug: dataset.slug } } };
    return (
        <DatasetWorkbench
            title={`Edit ${dataset.name}`}
            detail="Saving a changed query makes the next version of the dataset."
            dataset={dataset.slug}
            alias={
                dataset.sources.length === 1
                    ? (sources.find((source) => source.id === dataset.sources[0]?.id) ?? null)
                    : null
            }
            creating={false}
            initialDraft={initialDraft}
            initialDetails={initialDetails}
            initialSteps={initialSteps}
            models={dataset.models.map((slug, at) => ({
                slug,
                name: dataset.model_names?.[at] ?? slug,
            }))}
            nameProblem={(name) => datasetNameProblem(siblings, name, dataset.slug)}
            focusQuery={focusQuery}
            sources={sources}
            saveLabel="Save"
            backHref={datasetHref(dataset.slug)}
            onSave={async ({ details, body }) => {
                if (!sameDetails(detailsOf(details), initialDetails)) {
                    await patchDetails(dataset.slug, details);
                }
                if (body) {
                    await unwrap(api.PUT("/api/datasets/{slug}/mapping", { ...path, body }));
                }
                await refresh();
                return dataset.slug;
            }}
        />
    );
}
