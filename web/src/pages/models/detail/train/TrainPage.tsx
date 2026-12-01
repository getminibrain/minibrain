import {
    IconArrowsMaximize,
    IconGitCompare,
    IconListCheck,
    IconPencil,
    IconSchool,
    IconScript,
    IconStack2,
    IconThumbUp,
    IconTrophy,
} from "@tabler/icons-react";
import { useQuery } from "@tanstack/react-query";
import { useParams, useRouter, useRouterState } from "@tanstack/react-router";
import {
    Button,
    ConfirmDialog,
    Dialog,
    DialogContent,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    MarkdownDiff,
    MarkdownEditor,
    type MarkdownEditorHandle,
    Textarea,
    cn,
    markdownOutline,
} from "obp-ui";
import { type KeyboardEvent, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { type ModelDetail, type ModelRow, type VersionInfo, api, unwrap } from "~/api/client";
import { useFeedbackTrainingRows } from "~/api/feedbackQueries";
import { useAllModels, useModel, useVersions } from "~/api/queries";
import { CreateLayout, FormCard } from "~/components/CreateLayout";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { FormControl, FormGroup, FormRow } from "~/components/FormRows";
import { PageCrumbs } from "~/components/PageCrumbs";
import { PageHeader } from "~/components/PageHeader";
import { PickSelect } from "~/components/PickSelect";
import { Page } from "~/components/Section";
import { ModelNotFound } from "~/components/models/ModelNotFound";
import { count } from "~/lib/format";
import { useSearchParam } from "~/lib/listSearch";
import {
    type TrainMethod,
    type TrainingMethod,
    modelPageHref,
    trainingMethodOf,
} from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { beingDeleted } from "~/lib/teardown";
import { relativeTime } from "~/lib/time";
import { METHOD_LABELS, METHOD_META, METHOD_PURPOSE } from "~/lib/trainingMethods";
import { ModelDataNotice } from "../../../data/versionData";
import { baseNameOf, isDeployed, modelCrumbs, nextVersion, trainBlock } from "../header";
import { liveOf } from "../makeLive";
import { scored } from "../versionState";
import { MethodRow } from "./method";
import { AUTO, HeldOutWarning, fitText } from "./parts";
import { MIN_HELD_OUT, duration, startFrom } from "./recipe";
import { RunSummary, problemsOf, statusOf } from "./summary";
import { TrainingCard } from "./training";
import { type TrainRun, type TrainStart, useTrainRun } from "./useTrainRun";

const INSTRUCTIONS_ANCHOR = "instructions";

const MAX_INSTRUCTIONS = 32000;

const CHARACTERS_PER_TOKEN = 4;

const COUNT_AFTER_MS = 400;

const COUNTER_FROM = 0.9;

const SECTIONS_FROM = 2;

const METHOD_ICONS: Record<TrainingMethod, ReactNode> = {
    sft: <IconListCheck />,
    full: <IconStack2 />,
    dpo: <IconThumbUp />,
    grpo: <IconTrophy />,
};

function methodDefault(method: TrainMethod, detail: ModelDetail): string {
    return method === "instructions" ? detail.default_instructions : detail.trained_instructions;
}

type Field = "method" | "data" | "compute" | "rank" | "seqLen" | "instructions";

type FieldProblems = Partial<Record<Field, string>>;

const FIELD_ORDER: Field[] = ["method", "data", "compute", "rank", "seqLen", "instructions"];

const FIELD_IDS: Record<Field, string> = {
    method: "train-method",
    data: "train-data",
    compute: "train-compute",
    rank: "train-rank",
    seqLen: "train-seq",
    instructions: "train-instructions",
};

const PARAMETER_FIELDS: Field[] = ["rank", "seqLen"];

const TRAINING_CHOICES = ["sft", "full", "dpo", "grpo"] as const;

function FieldError({ text }: { text: string | undefined }) {
    return text ? <p className="text-sm text-destructive">{text}</p> : null;
}

function fieldProblems(run: TrainRun, text: string): FieldProblems {
    const found: FieldProblems = {};
    if (run.training) {
        if (!run.chosen) {
            found.data = "Add training data first: training needs examples.";
        }
        const own = run.issues.filter((issue) => issue.field !== "compute");
        for (const issue of own.length > 0 ? own : run.issues) {
            if (
                issue.field === "compute" ||
                issue.field === "rank" ||
                issue.field === "seqLen" ||
                issue.field === "method"
            ) {
                found[issue.field] ??= issue.text;
            }
        }
    }
    if (text.length > MAX_INSTRUCTIONS) {
        found.instructions = `Shorten the instructions to ${count(MAX_INSTRUCTIONS)} characters; they have ${count(text.length)}.`;
    }
    return found;
}

function focusField(field: Field) {
    window.requestAnimationFrame(() => {
        const element = document.getElementById(FIELD_IDS[field]);
        element?.scrollIntoView({ block: "center" });
        element?.focus({ preventScroll: true });
    });
}

function submitsOnEnter(target: HTMLElement): boolean {
    if (target.getAttribute("role") === "radio") {
        return true;
    }
    return target instanceof HTMLInputElement && target.getAttribute("aria-expanded") !== "true";
}

function numberParam(value: string | null): number | null {
    if (value === null || value.trim() === "") {
        return null;
    }
    const found = Number(value);
    return Number.isInteger(found) ? found : null;
}

function lastTrained(versions: VersionInfo[], method: TrainMethod): VersionInfo | undefined {
    return versions
        .filter((version) => version.kind !== "prompt" && (version.method ?? "sft") === method)
        .reduce<VersionInfo | undefined>(
            (best, version) => (best && best.number > version.number ? best : version),
            undefined,
        );
}

function useStart(versions: VersionInfo[], method: TrainMethod): TrainStart {
    const from = numberParam(useSearchParam("from"));
    const data = numberParam(useSearchParam("data"));
    const continued = numberParam(useSearchParam("start"));
    const source =
        from === null
            ? lastTrained(versions, method)
            : versions.find((item) => item.number === from);
    const start = startFrom(source?.recipe, trainingMethodOf(method) ?? "sft");
    const fromData = from === null ? null : (source?.dataset_version_id ?? null);
    return {
        ...start,
        data: data ?? fromData,
        from: from === null ? null : (source?.number ?? null),
        startVersion: continued,
    };
}

function methodParam(value: string | null): TrainMethod {
    return value === "instructions" ? "instructions" : (trainingMethodOf(value) ?? "sft");
}

function useMethod(): [TrainMethod, (next: TrainMethod) => void] {
    const router = useRouter();
    const location = useRouterState({ select: (state) => state.location });
    const method = methodParam(useSearchParam("method"));
    const choose = (next: TrainMethod) => {
        const search = new URLSearchParams(location.searchStr);
        if (next === "sft") {
            search.delete("method");
        } else {
            search.set("method", next);
        }
        const query = search.toString();
        router.history.replace(`${location.pathname}${query ? `?${query}` : ""}`);
    };
    return [method, choose];
}

function FeedbackRowsNote({
    slug,
    datasetVersion,
    data,
}: {
    slug: string;
    datasetVersion: number;
    data: string;
}) {
    const found = useFeedbackTrainingRows(slug, datasetVersion);
    const rows = found.data?.rows ?? 0;
    if (rows === 0) {
        return null;
    }
    return (
        <p className="text-sm text-muted-foreground tabular-nums">
            {`This run adds ${count(rows)} accepted feedback ${rows === 1 ? "row" : "rows"} to ${data}.`}
        </p>
    );
}

function DataRow({ row, detail, run }: { row: ModelRow; detail: ModelDetail; run: TrainRun }) {
    const chosen = run.chosen;
    if (!chosen) {
        return (
            <FormRow label="Data">
                <p id={FIELD_IDS.data} tabIndex={-1} className="text-destructive outline-none">
                    Add training data first: training needs examples.
                </p>
            </FormRow>
        );
    }
    const dataset = detail.dataset_name ?? detail.dataset ?? "Data";
    return (
        <FormRow id="train-data" label="Data" align="start">
            <FormControl>
                <PickSelect
                    id="train-data"
                    value={String(chosen.id)}
                    onChange={(next) => run.setPicked(Number(next))}
                    options={run.saved.map((item, index) => ({
                        value: String(item.id),
                        disabled: Boolean(item.too_few_rows),
                        description: item.too_few_rows ?? undefined,
                        label: `${dataset} v${item.number ?? "–"}${index === 0 ? " · latest" : ""}`,
                        meta: [
                            `${count(item.counts.train ?? item.rows)} rows`,
                            relativeTime(item.taken_at ?? item.created_at),
                        ].join(" · "),
                    }))}
                />
                <FeedbackRowsNote
                    slug={row.key}
                    datasetVersion={chosen.id}
                    data={`${dataset} v${chosen.number ?? "–"}`}
                />
                <ModelDataNotice slug={row.key} />
                {run.heldOut < MIN_HELD_OUT && <HeldOutWarning heldOut={run.heldOut} />}
            </FormControl>
        </FormRow>
    );
}

type Counted = { tokens: number | null; context_tokens: number | null };

function useInstructionTokens(slug: string, text: string): Counted | undefined {
    const [settled, setSettled] = useState(text);
    useEffect(() => {
        const timer = setTimeout(() => setSettled(text), COUNT_AFTER_MS);
        return () => clearTimeout(timer);
    }, [text]);
    const counted = useQuery({
        queryKey: ["instruction-tokens", slug, settled],
        queryFn: () =>
            unwrap(
                api.POST("/api/models/{name}/instructions/tokens", {
                    params: { path: { name: slug } },
                    body: { text: settled },
                }),
            ),
        placeholderData: (previous) => previous,
        staleTime: Number.POSITIVE_INFINITY,
    });
    return counted.data;
}

function tokenText(length: number, counted: Counted | undefined): string {
    const exact = counted?.tokens ?? null;
    const tokens = exact ?? Math.ceil(length / CHARACTERS_PER_TOKEN);
    const prefix = exact === null ? "≈ " : "";
    const context = counted?.context_tokens;
    return context
        ? `${prefix}${count(tokens)} of ${count(context)} tokens`
        : `${prefix}${count(tokens)} tokens`;
}

function InstructionsCount({ length, counted }: { length: number; counted: Counted | undefined }) {
    const nearLimit = length >= MAX_INSTRUCTIONS * COUNTER_FROM;
    const context = counted?.context_tokens;
    const overContext =
        context !== null && context !== undefined && (counted?.tokens ?? 0) > context;
    return (
        <span
            className={cn(
                "ml-auto text-sm tabular-nums",
                length >= MAX_INSTRUCTIONS || overContext
                    ? "text-destructive"
                    : "text-muted-foreground",
            )}
        >
            {tokenText(length, counted)}
            {nearLimit && ` · ${count(length)} / ${count(MAX_INSTRUCTIONS)} characters`}
        </span>
    );
}

function InstructionsChanges({ baseline, text }: { baseline: string; text: string }) {
    if (text.trim() === baseline.trim()) {
        return (
            <p className="flex-1 rounded-md border border-input bg-input-background px-2.5 py-1.5 text-base text-muted-foreground">
                Same as the current instructions.
            </p>
        );
    }
    return (
        <MarkdownDiff
            aria-label="Changes from the current instructions"
            original={baseline}
            value={text}
            fill
        />
    );
}

function InstructionsEditor({
    text,
    baseline,
    placeholder,
    counted,
    onText,
}: {
    text: string;
    baseline: string;
    placeholder: string;
    counted: Counted | undefined;
    onText: (text: string) => void;
}) {
    const [open, setOpen] = useState(false);
    const [editing, setEditing] = useState(true);
    const [topLine, setTopLine] = useState(1);
    const editor = useRef<MarkdownEditorHandle>(null);
    const headings = useMemo(() => markdownOutline(text), [text]);
    const current = headings.filter((heading) => heading.line <= topLine).at(-1);
    const show = () => {
        setEditing(true);
        setTopLine(1);
        setOpen(true);
    };
    return (
        <Dialog open={open} onOpenChange={setOpen}>
            <Button type="button" variant="ghost" size="sm" onClick={show}>
                <IconArrowsMaximize />
                Expand
            </Button>
            <DialogContent
                className="flex h-[min(60rem,calc(100dvh-4rem))] flex-col sm:max-w-6xl"
                initialFocus={false}
            >
                <DialogHeader className="flex-row items-center gap-3 pr-10">
                    <DialogTitle>Instructions</DialogTitle>
                    {editing && headings.length >= SECTIONS_FROM && (
                        <div className="ml-auto w-64">
                            <PickSelect
                                id="instructions-section"
                                value={current ? String(current.line) : null}
                                placeholder="Jump to section"
                                compact
                                options={headings.map((heading) => ({
                                    value: String(heading.line),
                                    label: heading.title,
                                }))}
                                onChange={(line) => editor.current?.scrollToLine(Number(line))}
                            />
                        </div>
                    )}
                    <Button
                        type="button"
                        variant="outline"
                        className={
                            editing && headings.length >= SECTIONS_FROM ? undefined : "ml-auto"
                        }
                        onClick={() => setEditing(!editing)}
                    >
                        {editing ? <IconGitCompare /> : <IconPencil />}
                        {editing ? "Compare with current" : "Back to editing"}
                    </Button>
                </DialogHeader>
                <div className="flex min-h-0 flex-1 gap-6">
                    <div hidden={!editing} className="flex min-w-0 flex-1 flex-col">
                        <MarkdownEditor
                            ref={editor}
                            aria-label="Instructions"
                            value={text}
                            maxLength={MAX_INSTRUCTIONS}
                            placeholder={placeholder}
                            onValueChange={onText}
                            onTopLineChange={setTopLine}
                            autoFocus
                            fill
                        />
                    </div>
                    {!editing && <InstructionsChanges baseline={baseline} text={text} />}
                </div>
                <DialogFooter className="items-center">
                    <InstructionsCount length={text.length} counted={counted} />
                    <Button type="button" onClick={() => setOpen(false)}>
                        Done
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function ResetLink({ label, onClick }: { label: string; onClick: () => void }) {
    return (
        <button
            type="button"
            className="w-fit rounded-sm text-sm text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            onClick={onClick}
        >
            {label}
        </button>
    );
}

function InstructionsRow({
    detail,
    fallback,
    text,
    error,
    onText,
}: {
    detail: ModelDetail;
    fallback: string;
    text: string;
    error: string | undefined;
    onText: (text: string) => void;
}) {
    const baseline = detail.instructions || fallback;
    const changed = text.trim() !== baseline.trim();
    const custom = text.trim() !== fallback.trim();
    const counted = useInstructionTokens(detail.slug, text);
    return (
        <FormRow
            id="train-instructions"
            label="Instructions"
            align="start"
            tip="The system prompt. The new version keeps its own copy, and later versions start from it."
        >
            <FormControl width="wide">
                <div id={INSTRUCTIONS_ANCHOR} className="flex scroll-my-24 flex-col gap-1.5">
                    <Textarea
                        id="train-instructions"
                        className="max-h-[calc(12lh+0.875rem)] min-h-[calc(4lh+0.875rem)] overflow-y-auto"
                        value={text}
                        maxLength={MAX_INSTRUCTIONS}
                        aria-invalid={error ? true : undefined}
                        placeholder={fallback}
                        onChange={(event) => onText(event.target.value)}
                    />
                    <div className="flex items-center gap-3">
                        <InstructionsEditor
                            text={text}
                            baseline={baseline}
                            placeholder={fallback}
                            counted={counted}
                            onText={onText}
                        />
                        {changed && baseline !== fallback && (
                            <ResetLink label="Reset to current" onClick={() => onText(baseline)} />
                        )}
                        {custom && (
                            <ResetLink label="Reset to default" onClick={() => onText(fallback)} />
                        )}
                        <InstructionsCount length={text.length} counted={counted} />
                    </div>
                    <FieldError text={error} />
                </div>
            </FormControl>
        </FormRow>
    );
}

function automaticMeta(run: TrainRun): string {
    if (run.pools.length === 0) {
        return "the worker that takes it plans it";
    }
    return run.pools.some((item) => item.best) ? "any pool that fits" : "too large for every pool";
}

function ComputeRow({ run, error }: { run: TrainRun; error: string | undefined }) {
    return (
        <FormRow id="train-compute" label="Pool">
            <FormControl>
                <PickSelect
                    id="train-compute"
                    value={run.compute}
                    invalid={Boolean(error)}
                    onChange={run.setCompute}
                    options={[
                        {
                            value: AUTO,
                            label: "Automatic",
                            meta: automaticMeta(run),
                        },
                        ...run.pools.map((item, index) => ({
                            value: item.name,
                            label: item.name,
                            meta: item.best
                                ? `${fitText(item.best.chosen)} · ≈ ${duration(item.best.minutes)}`
                                : item.reason,
                            description: item.description ?? undefined,
                            disabled: !item.best && item.name !== run.compute,
                            separated: index === 0,
                        })),
                        ...(run.info?.closed_pools ?? []).map((item, index) => ({
                            value: item.name,
                            label: item.name,
                            meta: "Not used for training",
                            description: item.description ?? undefined,
                            disabled: true,
                            separated: run.pools.length === 0 && index === 0,
                        })),
                    ]}
                />
                <FieldError text={error} />
            </FormControl>
        </FormRow>
    );
}

function againstOf(row: ModelRow, versions: VersionInfo[]): string | null {
    const live = isDeployed(row) ? liveOf(versions) : undefined;
    if (scored(live)) {
        return `live v${live.number}`;
    }
    const zero = versions.find((version) => version.number === 0);
    return scored(zero) ? "v0" : null;
}

function captionOf(
    method: TrainMethod,
    row: ModelRow,
    detail: ModelDetail,
    versions: VersionInfo[],
    run: TrainRun,
    base: string,
): string {
    const against = againstOf(row, versions);
    const scored = `${count(run.heldOut)} held-out rows${against ? ` against ${against}` : ""}`;
    if (method === "instructions") {
        return `Saves new instructions on ${base} and scores them on ${scored}.`;
    }
    const dataset = detail.dataset_name ?? detail.dataset ?? "the dataset";
    const data = run.chosen ? `${dataset} v${run.chosen.number ?? "–"}` : dataset;
    const start = run.startVersion === null ? base : `v${run.startVersion}`;
    if (method === "dpo") {
        return `Tunes ${start} on preference pairs from accepted feedback, then scores it on ${scored}.`;
    }
    if (method === "grpo") {
        return `Rewards the answers of ${start} to ${data} with its graders, then scores it on ${scored}.`;
    }
    if (method === "full") {
        return `Fine-tunes every weight of ${base} on ${data}, then scores it on ${scored}.`;
    }
    return `Fine-tunes ${base} on ${data}, then scores it on ${scored}.`;
}

function blockFor(method: TrainMethod, row: ModelRow, detail: ModelDetail): string | null {
    if (method !== "instructions") {
        return trainBlock(row, detail);
    }
    return beingDeleted(row)
        ? "It is being deleted."
        : (detail.dataset_version?.too_few_rows ?? null);
}

function trainCrumbs(row: ModelRow) {
    return modelCrumbs(row, [{ label: `Train v${nextVersion(row)}` }]);
}

function TrainForm({
    row,
    detail,
    versions,
    start,
    method,
    onMethod,
    title,
    base,
    text,
    setText,
}: {
    row: ModelRow;
    detail: ModelDetail;
    versions: VersionInfo[];
    start: TrainStart;
    method: TrainMethod;
    onMethod: (method: TrainMethod) => void;
    title: string;
    base: string;
    text: string;
    setText: (text: string) => void;
}) {
    const router = useRouter();
    const fallback = methodDefault(method, detail);
    const baseline = detail.instructions || fallback;
    const changed = text.trim() !== baseline.trim();
    const submitted = text.trim() === fallback.trim() ? "" : text;
    const blocked = blockFor(method, row, detail);
    const back = () => router.history.push(modelPageHref(row.key, "versions"));
    const run = useTrainRun({
        row,
        detail,
        versions,
        start,
        blocked,
        method,
        instructions: changed ? submitted : null,
    });
    const [attempted, setAttempted] = useState(false);
    const problems = fieldProblems(run, text);
    const marked = FIELD_ORDER.filter((field) => problems[field]);
    const shownFor = (field: Field) => (attempted ? problems[field] : undefined);
    const attempt = () => {
        if (run.create.isPending) {
            return;
        }
        const first = marked[0];
        if (blocked || first) {
            setAttempted(true);
        }
        if (first) {
            if (PARAMETER_FIELDS.includes(first)) {
                run.setOpen(true);
            }
            focusField(first);
            return;
        }
        run.submit();
    };
    const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
        if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) {
            return;
        }
        const target = event.target as HTMLElement;
        if (event.currentTarget.contains(target) && submitsOnEnter(target)) {
            event.preventDefault();
            attempt();
        }
    };
    const instructionsRow = (
        <InstructionsRow
            detail={detail}
            fallback={fallback}
            text={text}
            error={shownFor("instructions")}
            onText={setText}
        />
    );
    const training = method !== "instructions";
    const SubmitIcon = training ? IconSchool : IconScript;
    const serveOnly = detail.serve_only ?? row.serve_only;
    const trained = trainingMethodOf(method);
    const form = (
        <>
            <FormCard>
                <FormGroup>
                    <FormRow
                        id="train-method"
                        label="Method"
                        align="start"
                        tip="How the new version learns. Every method is scored on the same held-out rows, and the deploy rule applies the same way."
                    >
                        <FormControl width="wide">
                            <PickSelect
                                id="train-method"
                                large
                                value={method}
                                invalid={Boolean(shownFor("method"))}
                                onChange={(next) => onMethod(next as TrainMethod)}
                                options={[
                                    ...TRAINING_CHOICES.map((value) => ({
                                        value,
                                        icon: METHOD_ICONS[value],
                                        label: METHOD_LABELS[value],
                                        meta: serveOnly ? serveOnly.reason : METHOD_META[value],
                                        description: METHOD_PURPOSE[value],
                                        disabled: Boolean(serveOnly),
                                    })),
                                    {
                                        value: "instructions",
                                        icon: <IconScript />,
                                        label: "Instructions only (no training)",
                                        meta: "scored at once",
                                        description:
                                            "Changes only the instructions on the base. Scored in a minute, with no training.",
                                        separated: true,
                                    },
                                ]}
                            />
                        </FormControl>
                    </FormRow>
                    {(trained === "dpo" || trained === "grpo") && (
                        <MethodRow run={run} versions={versions} error={shownFor("method")} />
                    )}
                    <DataRow row={row} detail={detail} run={run} />
                    {training ? (
                        <ComputeRow run={run} error={shownFor("compute")} />
                    ) : (
                        instructionsRow
                    )}
                </FormGroup>
            </FormCard>
            {training && <TrainingCard run={run} />}
            {training && (
                <FormCard>
                    <FormGroup>{instructionsRow}</FormGroup>
                </FormCard>
            )}
        </>
    );
    return (
        <>
            <PageHeader
                title={title}
                crumbs={trainCrumbs(row)}
                caption={captionOf(method, row, detail, versions, run, base)}
            />
            <CreateLayout
                form={form}
                summary={
                    <RunSummary slug={row.key} run={run} blocked={blocked} changed={changed} />
                }
                summaryLabel="Run summary"
                submit={
                    <>
                        <SubmitIcon />
                        {training ? `Train v${run.number}` : `Create v${run.number}`}
                    </>
                }
                disabled={run.planning}
                loading={run.create.isPending}
                status={
                    attempted && marked.length > 1
                        ? `Fix the ${marked.length} fields marked in red`
                        : (shownFor("instructions") ?? statusOf(run, blocked))
                }
                problem={problemsOf(run, blocked).length > 0 || (attempted && marked.length > 0)}
                onSubmit={attempt}
                onCancel={back}
                onKeyDown={onKeyDown}
            />
            <ConfirmDialog
                open={run.breaking !== null}
                onOpenChange={(open) => !open && run.setBreaking(null)}
                title="This version changes the answers apps rely on"
                description={run.breaking ?? ""}
                confirmLabel={training ? "Train it anyway" : "Create it anyway"}
                destructive
                onConfirm={() => {
                    run.setBreaking(null);
                    return run.create.mutateAsync(true);
                }}
            />
        </>
    );
}

function Loaded({
    row,
    method,
    onMethod,
    title,
    base,
}: {
    row: ModelRow;
    method: TrainMethod;
    onMethod: (method: TrainMethod) => void;
    title: string;
    base: string;
}) {
    const detail = useModel(row.key);
    const versions = useVersions(row.key);
    const list = versions.data;
    const start = useStart(list ?? [], method);
    const [text, setText] = useState<string | null>(null);
    return (
        <>
            {detail.data && list ? (
                <TrainForm
                    key={method}
                    row={row}
                    detail={detail.data}
                    versions={list}
                    start={start}
                    method={method}
                    onMethod={onMethod}
                    title={title}
                    base={base}
                    text={text ?? (detail.data.instructions || methodDefault(method, detail.data))}
                    setText={setText}
                />
            ) : (
                <>
                    <PageHeader title={title} crumbs={trainCrumbs(row)} />
                    {detail.error || versions.error ? (
                        <QueryError
                            heading="h2"
                            error={detail.error ?? versions.error}
                            retry={() => Promise.all([detail.refetch(), versions.refetch()])}
                        />
                    ) : (
                        <p className="text-muted-foreground">Loading…</p>
                    )}
                </>
            )}
        </>
    );
}

export function TrainPage() {
    const { name = "" } = useParams({ strict: false }) as { name?: string };
    const models = useAllModels();
    const [method, setMethod] = useMethod();
    const row = models.data?.find((item) => item.key === name);
    if (!row || row.kind !== "custom") {
        return (
            <Page>
                <PageCrumbs
                    items={[
                        { label: "Models", href: modelsHref() },
                        { label: name, href: row ? modelPageHref(row.key) : undefined },
                        { label: "Train" },
                    ]}
                />
                {models.isLoading ? (
                    <p className="text-muted-foreground">Loading…</p>
                ) : models.error ? (
                    <QueryError error={models.error} retry={models.refetch} />
                ) : row ? (
                    <NotFoundState
                        title="Base models can't be trained"
                        primary={{
                            label: "Add model",
                            href: `/models/new?base=${encodeURIComponent(row.key)}`,
                        }}
                        secondary={{ label: `Go to ${row.name}`, href: modelPageHref(row.key) }}
                    >
                        {`${row.name} is a base model. Add a custom model on it, then train that.`}
                    </NotFoundState>
                ) : (
                    <ModelNotFound name={name} />
                )}
            </Page>
        );
    }
    const title =
        method !== "instructions"
            ? `Train version v${nextVersion(row)} of ${row.name}`
            : `New version v${nextVersion(row)} of ${row.name}`;
    return (
        <Page>
            <Loaded
                key={row.key}
                row={row}
                method={method}
                onMethod={setMethod}
                title={title}
                base={baseNameOf(models.data, row.base_model)}
            />
        </Page>
    );
}
