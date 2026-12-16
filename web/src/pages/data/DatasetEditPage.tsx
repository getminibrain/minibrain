import {
    IconAlertCircle,
    IconAlertTriangle,
    IconArrowLeft,
    IconCircleCheck,
    IconCode,
    IconDeviceFloppy,
    IconLayoutGridAdd,
    IconLoader2,
    IconPlayerPlay,
    IconWand,
    IconX,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Badge,
    Button,
    ConfirmDialog,
    Kbd,
    Link,
    ModeSwitch,
    type SqlEditorHandle,
    Tabs,
    TabsList,
    TabsTrigger,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type DatasetSummary, type SourceSummary, api, unwrap } from "~/api/client";
import { useDataSettings } from "~/api/dataQueries";
import { fetchCompiled, proposalOf, useCompiled, useParsed } from "~/api/mappingQueries";
import { ErrorLine } from "~/components/Section";
import { useSearchParam } from "~/lib/listSearch";
import { problemText, sqlProblem } from "~/lib/sqlError";
import { useResizableWidth } from "~/lib/useResizableWidth";
import { BuiltFrom } from "./BuiltFrom";
import { LabelCleanup } from "./CleanupGroup";
import { useDatasetRefresh } from "./DatasetDetail";
import { AutoControls, type EditorStep, PickFirstSource, StepsPanel } from "./EditorBar";
import { RowsStep, mappableOf } from "./MappingEditor";
import { type Fix, ProblemCounts, limitsOf, verdictOf } from "./QualityTab";
import { SqlHelpTip, SqlInsertControls, SqlRunControls, SqlStep } from "./QueryEditor";
import {
    AUTO_RUN_ROWS,
    EditorTranscripts,
    type PreviewView,
    type QualityProps,
    QueryChecks,
    QueryOverview,
    QueryPreviewPanel,
    useLivePreview,
    useSettled,
} from "./QueryPreview";
import { SampleOffer, useOverLimit } from "./SampleOffer";
import {
    type ColumnSwap,
    SchemaChangeNote,
    useDebouncedJson,
    useSchemaCheck,
} from "./SchemaChange";
import { PersonalSteps, TextSteps, patternsProblem } from "./StepsForm";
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
import { type Cleanup, wrappedSql } from "./cleanup";
import {
    type Details,
    DetailsSections,
    TitleField,
    described,
    detailsOf,
    patchDetails,
    sameDetails,
    tagsProblem,
} from "./detailsForm";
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
import { EMPTY_MAPPING, complete, renamedMapping, shapeOf } from "./mapping";
import { type Described, ResizeHandle, useDataRefresh } from "./parts";
import {
    type Summary,
    labelsSummary,
    personalSummary,
    rowsSummary,
    textSummary,
} from "./recipeSummary";
import { defaultName, sharedColumns, unionSql } from "./sql";
import { NO_STEPS, type Steps, cleanSteps, sameSteps, stepsOf } from "./steps";
import {
    type Fixed,
    type Focusing,
    RUN_KEYS,
    fixContext,
    focusedSql,
    queriedSources,
    rowsToRead,
    schemaCheckOf,
    useFocusWithin,
    useLeaveGuard,
    useRunKey,
    waitingText,
} from "./workbenchParts";

const DRAWER_WIDTH = {
    key: "minibrain.data.editorDrawerWidth",
    initial: null,
    min: 320,
    max: 720,
    edge: "left" as const,
};
const EDITOR_HEIGHT = {
    key: "minibrain.data.editorSqlHeight",
    initial: null,
    min: 160,
    max: 1200,
    edge: "bottom" as const,
};
const MODES = [
    { value: "columns", label: "Auto", icon: <IconWand /> },
    { value: "sql", label: "SQL", icon: <IconCode /> },
];

type Drawer = "overview" | "steps" | "quality" | "transcripts";

const DRAWER_TABS: { key: Drawer; label: string }[] = [
    { key: "overview", label: "Overview" },
    { key: "steps", label: "Steps" },
    { key: "quality", label: "Quality" },
    { key: "transcripts", label: "Transcripts" },
];

type Saving = { details: Described; body: MappingBody | null };

function barStep(
    key: string,
    title: string,
    about: string,
    summary: Summary,
    body: ReactNode,
): EditorStep {
    return {
        key,
        title,
        about,
        summary: summary.text,
        tone: summary.tone,
        active: Boolean(summary.active),
        body,
    };
}

function HeaderVerdict({
    preview,
    onOpen,
}: {
    preview: ReturnType<typeof useLivePreview>;
    onOpen: () => void;
}) {
    if (preview.error) {
        return (
            <Badge variant="destructive">
                <IconAlertCircle />
                The query failed
            </Badge>
        );
    }
    const checks = preview.counted?.checks;
    if (!checks) {
        return null;
    }
    const verdict = verdictOf(checks);
    const variant =
        verdict.tone === "success"
            ? "success"
            : verdict.tone === "warning"
              ? "warning"
              : "destructive";
    return (
        <Badge asChild variant={variant}>
            <button type="button" className="cursor-pointer tabular-nums" onClick={onOpen}>
                {verdict.tone === "success" ? <IconCircleCheck /> : <IconAlertTriangle />}
                {verdict.text}
            </button>
        </Badge>
    );
}

function QueryStatus({
    preview,
    waiting,
}: {
    preview: ReturnType<typeof useLivePreview>;
    waiting: string | null;
}) {
    if (preview.error) {
        return (
            <StatusLine tone="text-destructive" icon={<IconAlertCircle />}>
                The query failed
            </StatusLine>
        );
    }
    if (waiting) {
        return <StatusLine tone="text-muted-foreground">{waiting}</StatusLine>;
    }
    if (preview.running || (preview.counting && !preview.counted)) {
        return (
            <StatusLine
                tone="text-muted-foreground"
                icon={<IconLoader2 className="animate-spin motion-reduce:animate-none" />}
            >
                Running…
            </StatusLine>
        );
    }
    if (preview.sql === null) {
        return <StatusLine tone="text-muted-foreground">Not run yet</StatusLine>;
    }
    return (
        <StatusLine tone="text-success" icon={<IconCircleCheck />}>
            No errors
        </StatusLine>
    );
}

function StatusLine({
    tone,
    icon,
    children,
}: {
    tone: string;
    icon?: ReactNode;
    children: ReactNode;
}) {
    return (
        <output
            aria-live="polite"
            className={cn(
                "flex min-w-0 items-center gap-1.5 text-sm [&_svg]:size-4 [&_svg]:shrink-0",
                tone,
            )}
        >
            {icon}
            <span className="truncate">{children}</span>
        </output>
    );
}

function Notice({ children }: { children: ReactNode }) {
    return (
        <div className="mx-3 mb-3 shrink-0 rounded-xl border border-raised-edge bg-raised px-4 py-2.5">
            {children}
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
    const [previewView, setPreviewView] = useState<PreviewView>("records");
    const [drawer, setDrawer] = useState<Drawer>("overview");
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
    const [carriedSql, setCarriedSql] = useState<string | null>(null);
    const live = previewSql(draft, sources, compiled);
    const reading = rowsToRead(queriedSources(draft, sources, alias));
    const auto = reading !== null && reading < AUTO_RUN_ROWS;
    const [autoChoice, setAutoChoice] = useState<boolean | null>(null);
    const autoRun = draft.mode === "sql" ? (autoChoice ?? auto) : auto;
    const [completing, setCompleting] = useState(false);
    const { settled, stale, pausing, runNow } = useSettled(
        live,
        draft.mode === "columns",
        autoRun,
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
    const drawerWidth = useResizableWidth(DRAWER_WIDTH);
    const editorHeight = useResizableWidth(EDITOR_HEIGHT);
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
    const [proposeError, setProposeError] = useState<unknown>(null);
    const propose = async (from: Draft, preset: string | null) => {
        const ids = chosenSources(from, sources).map((item) => item.id);
        if (ids.length === 0) {
            return;
        }
        proposing.current += 1;
        const token = proposing.current;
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
    const toSql = () => {
        const next = sqlDraft(draft, compiled?.sql ?? null);
        setCarriedSql(next.sql);
        setDraft(next);
    };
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
        const untouched = carriedSql !== null && draft.sql.trim() === carriedSql.trim();
        if (!draft.sql.trim() || untouched) {
            setDraft({ ...draft, mode: "columns" });
            return;
        }
        setDiscarding(true);
    };
    const wantedMode = useSearchParam("mode");
    const following = useRef({ done: false, mode: draft.mode });
    const latestSwitch = useRef({ toSql, backToColumns });
    latestSwitch.current = { toSql, backToColumns };
    useEffect(() => {
        const state = following.current;
        if (state.done) {
            return;
        }
        if (wantedMode === "sql" && draft.mode === "columns") {
            if (draft.sources.length === 0 || compiled || compileError) {
                state.done = true;
                latestSwitch.current.toSql();
            }
            return;
        }
        if (wantedMode === "auto" && draft.mode === "sql") {
            if (parsing.parsed) {
                state.done = true;
                if (parsedMapping) {
                    latestSwitch.current.backToColumns();
                }
            }
            return;
        }
        state.done = true;
    }, [
        wantedMode,
        draft.mode,
        draft.sources.length,
        compiled,
        compileError,
        parsing.parsed,
        parsedMapping,
    ]);
    useEffect(() => {
        const state = following.current;
        if (!state.done || state.mode === draft.mode) {
            return;
        }
        state.mode = draft.mode;
        const params = new URLSearchParams(window.location.search);
        params.set("mode", draft.mode === "sql" ? "sql" : "auto");
        window.history.replaceState(
            window.history.state,
            "",
            `${window.location.pathname}?${params.toString()}`,
        );
    }, [draft.mode]);
    const over = useOverLimit(save.error, save.isPending && Boolean(save.variables?.body?.sample));
    const drafted = queryChanged ? draftBody(draft, sources) : null;
    const cleaned = cleanSteps(steps);
    const body = drafted
        ? { ...drafted, steps: cleaned.steps, recognisers: cleaned.recognisers }
        : null;
    const saved = save.isPending || save.isSuccess;
    const problem = !saved && details.name.trim() ? nameProblem(details.name) : null;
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
    const sql = draft.mode === "sql";
    const mappable = !sql && mappableOf(draft, sources);
    const pair = shapeOf(draft.mapping) === "pair";
    const cleanup = !sql && pair ? draft.cleanup : null;
    const setCleanup = (next: Cleanup) => setDraft({ ...draft, cleanup: next });
    const chosen = chosenSources(draft, sources);
    const unshared = !sql && chosen.length > 1 && sharedColumns(chosen).length === 0;
    const schemaNote = schemaChange && (
        <SchemaChangeNote
            change={schemaChange}
            onSwap={schemaFresh ? (swap) => void swapColumn(swap) : undefined}
        />
    );
    const editorSteps: EditorStep[] = [
        ...(mappable
            ? [
                  barStep(
                      "rows",
                      "Rows",
                      "Skip rows, filter them, or hold some out for testing.",
                      rowsSummary(draft.mapping),
                      <RowsStep draft={draft} sources={sources} onChange={setDraft} />,
                  ),
              ]
            : []),
        ...(mappable && pair
            ? [
                  barStep(
                      "labels",
                      "Labels",
                      "Settle inputs with several answers, cap or drop labels.",
                      labelsSummary(draft.cleanup),
                      <LabelCleanup
                          cleanup={draft.cleanup}
                          defaults={{
                              rare: limits?.minLabelRows ?? 10,
                              maxTokens: limits?.longTokens ?? 2048,
                              perLabel: context.perLabel,
                          }}
                          onChange={setCleanup}
                      />,
                  ),
              ]
            : []),
        barStep(
            "text",
            "Text",
            "Strip HTML, split long inputs, drop near duplicates.",
            textSummary(steps, cleanup),
            <TextSteps
                value={steps}
                cleanup={cleanup}
                maxTokens={limits?.longTokens ?? 2048}
                note={null}
                onChange={setSteps}
                onCleanup={setCleanup}
            />,
        ),
        barStep(
            "personal",
            "Personal data",
            "Mask or drop emails, numbers and names.",
            personalSummary(steps, cleanup, stepsProblem),
            <PersonalSteps
                value={steps}
                cleanup={cleanup}
                namesModel={settings?.names.model}
                note={null}
                onChange={setSteps}
                onCleanup={setCleanup}
            />,
        ),
    ];
    const stepsOn = editorSteps
        .filter((step) => step.active)
        .reduce((total, step) => total + step.summary.split(" · ").length, 0);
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
                <HeaderVerdict preview={preview} onOpen={() => setDrawer("overview")} />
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
                    {creating ? <IconLayoutGridAdd /> : <IconDeviceFloppy />}
                    {saveLabel}
                </Button>
            </div>
        </header>
    );
    const bar = (
        <div className="shrink-0 px-3 pt-2 pb-3">
            <ModeSwitch
                variant="folder"
                aria-label="Build rows with"
                options={MODES}
                value={draft.mode}
                onValueChange={switchMode}
            />
            <div
                role="toolbar"
                aria-label="Rows and steps"
                className="flex min-h-14 flex-wrap items-center gap-2 rounded-xl border border-raised-edge bg-raised p-2"
            >
                {sql ? (
                    <>
                        <SqlInsertControls draft={draft} sources={sources} editor={sqlEditor} />
                        <SqlRunControls
                            editor={sqlEditor}
                            canRun={live !== null}
                            autoRun={autoRun}
                            onRunAll={run}
                            onAutoRun={setAutoChoice}
                        />
                        <SqlHelpTip />
                    </>
                ) : (
                    <>
                        <AutoControls
                            draft={draft}
                            sources={sources}
                            onPick={pickSources}
                            onChange={setDraft}
                        />
                        {!auto && (
                            <Button variant="outline" disabled={live === null} onClick={run}>
                                <IconPlayerPlay />
                                Run
                                <Kbd>{RUN_KEYS}</Kbd>
                            </Button>
                        )}
                    </>
                )}
                <span className="ml-auto flex min-w-0 items-center pr-2">
                    <QueryStatus preview={preview} waiting={waiting} />
                </span>
            </div>
        </div>
    );
    const saveNotice =
        over && body ? (
            <Notice>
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
            </Notice>
        ) : (
            saveProblem && (
                <Notice>
                    <ErrorLine error={saveProblem.message} />
                </Notice>
            )
        );
    const autoNotices = !sql && (
        <>
            {schemaNote && <Notice>{schemaNote}</Notice>}
            {Boolean(proposeError) && (
                <Notice>
                    <ErrorLine error={proposeError} />
                </Notice>
            )}
            {Boolean(compileError) && (
                <Notice>
                    <ErrorLine error={compileError} />
                </Notice>
            )}
            {unshared && (
                <Notice>
                    <p className="text-muted-foreground">
                        These sources share no column names.{" "}
                        <Button
                            variant="link"
                            size="sm"
                            className="h-auto p-0 text-sm"
                            onClick={toSql}
                        >
                            Switch to SQL
                        </Button>{" "}
                        to join them or map their columns.
                    </p>
                </Notice>
            )}
        </>
    );
    const quality: QualityProps = {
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
    };
    const transcripts = { dataset, steps: { ...steps, recognisers: checkedPatterns }, models };
    return (
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            {header}
            <div className="flex min-h-0 flex-1">
                <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                    {bar}
                    {saveNotice}
                    {autoNotices}
                    <section
                        ref={queryBox}
                        aria-label="Rows"
                        className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 px-3 pb-3"
                    >
                        {sql && (
                            <div
                                className={cn(
                                    "relative flex max-h-[70%] min-h-40 shrink-0 flex-col",
                                    editorHeight.width === null && "h-[45%]",
                                )}
                                style={
                                    editorHeight.width === null
                                        ? undefined
                                        : { height: editorHeight.width }
                                }
                            >
                                <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-raised-edge bg-card">
                                    <SqlStep
                                        draft={draft}
                                        sources={sources}
                                        problem={runProblem ?? saveProblem}
                                        invalid={!runProblem && saveProblem !== null}
                                        editor={sqlEditor}
                                        mapping={{
                                            parsed: parsing.parsed,
                                            current: parsing.current,
                                            onBack: backToColumns,
                                        }}
                                        notice={schemaNote}
                                        onChange={setDraft}
                                        onRun={(text) => runNow(text, live)}
                                        onCompletingChange={setCompleting}
                                    />
                                </div>
                                <ResizeHandle
                                    label="the SQL editor"
                                    width={editorHeight}
                                    axis="y"
                                    className="-bottom-3 h-3 after:inset-x-auto after:left-1/2 after:h-1 after:w-10 after:-translate-x-1/2 after:rounded-full after:bg-border"
                                />
                            </div>
                        )}
                        <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-raised-edge bg-raised">
                            {!sql && chosen.length === 0 ? (
                                <PickFirstSource sources={sources} onPick={pickSources} />
                            ) : (
                                <QueryPreviewPanel
                                    preview={preview}
                                    errorElsewhere={
                                        sql && runProblem ? problemText(runProblem) : undefined
                                    }
                                    view={previewView}
                                    onView={setPreviewView}
                                    waiting={waiting}
                                    idle={
                                        sql
                                            ? "Write a query to see its rows."
                                            : "Pick a source to see its rows."
                                    }
                                    pickable={!sql && pair ? sharedColumns(chosen) : undefined}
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
                                    focus={focus}
                                    onShowAll={() => setFocus(null)}
                                    onOpenQuality={() => setDrawer("overview")}
                                />
                            )}
                        </div>
                    </section>
                </div>
                <aside
                    aria-label="Side panel"
                    className={cn(
                        "relative flex shrink-0 flex-col border-l",
                        drawerWidth.width === null && "w-96 2xl:w-[28rem]",
                    )}
                    style={drawerWidth.width === null ? undefined : { width: drawerWidth.width }}
                >
                    <Tabs
                        value={drawer}
                        onValueChange={(next) => setDrawer(next as Drawer)}
                        className="shrink-0 border-b px-3 pt-2"
                    >
                        <TabsList variant="line">
                            {DRAWER_TABS.map((tab) => (
                                <TabsTrigger key={tab.key} value={tab.key}>
                                    {tab.label}
                                    {tab.key === "quality" && (
                                        <ProblemCounts checks={preview.counted?.checks} />
                                    )}
                                    {tab.key === "steps" && stepsOn > 0 && (
                                        <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-secondary px-1.5 text-sm leading-none font-semibold text-foreground tabular-nums">
                                            {stepsOn}
                                        </span>
                                    )}
                                </TabsTrigger>
                            ))}
                        </TabsList>
                    </Tabs>
                    <div className="min-h-0 flex-1 overflow-y-auto">
                        {drawer === "overview" && (
                            <BuiltFrom
                                draft={draft}
                                chosen={chosen}
                                queried={queriedSources(draft, sources, alias)}
                                steps={editorSteps}
                                onSteps={() => setDrawer("steps")}
                                note={detail}
                            />
                        )}
                        {drawer === "overview" && (
                            <QueryOverview preview={preview} quality={quality}>
                                <DetailsSections
                                    details={details}
                                    problem={tagProblem}
                                    onChange={setDetails}
                                />
                            </QueryOverview>
                        )}
                        {drawer === "steps" && <StepsPanel steps={editorSteps} />}
                        {drawer === "quality" && (
                            <QueryChecks preview={preview} dataset={dataset} />
                        )}
                        {drawer === "transcripts" && (
                            <EditorTranscripts preview={preview} transcripts={transcripts} />
                        )}
                    </div>
                    <ResizeHandle
                        label="the side panel"
                        width={drawerWidth}
                        className="right-auto -left-1"
                    />
                </aside>
            </div>
            <ConfirmDialog
                open={discarding}
                onOpenChange={setDiscarding}
                title="Switch to Auto?"
                description={`Auto cannot show this SQL${
                    parsing.parsed?.reason ? `: ${parsing.parsed.reason}` : ""
                }. It comes back with the columns you last picked, and the SQL you wrote is dropped.`}
                confirmLabel="Switch to Auto"
                destructive
                onConfirm={() => {
                    setDraft({ ...draft, mode: "columns" });
                }}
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
                try {
                    if (!sameDetails(detailsOf(details), initialDetails)) {
                        await patchDetails(dataset.slug, details);
                    }
                    if (body) {
                        await unwrap(api.PUT("/api/datasets/{slug}/mapping", { ...path, body }));
                    }
                } finally {
                    await refresh();
                }
                return dataset.slug;
            }}
        />
    );
}
