import {
    IconListDetails,
    IconRoute,
    IconSchool,
    IconScript,
    IconServer,
    IconTarget,
} from "@tabler/icons-react";
import { useParams, useRouter, useRouterState } from "@tanstack/react-router";
import { Breadcrumbs, ConfirmDialog, PickSelect, cn } from "obp-ui";
import { type KeyboardEvent, useState } from "react";
import type { ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { useFeedbackTrainingRows } from "~/api/feedbackQueries";
import { useAllModels, useModel, useVersions } from "~/api/queries";
import { CreateLayout, CreateLayoutSkeleton } from "~/components/CreateLayout";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import {
    FORM_GROUP_GAP,
    FORM_ROW_GAP,
    FormControl,
    FormError,
    FormRow,
    FormRows,
} from "~/components/FormRows";
import { PageHeader, PageHeaderSkeleton } from "~/components/PageHeader";
import { Page, PanelSection } from "~/components/Section";
import { ModelNotFound } from "~/components/models/ModelNotFound";
import { count } from "~/lib/format";
import { useSearchParam } from "~/lib/listSearch";
import { type TrainMethod, modelPageHref, trainingMethodOf } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { beingDeleted } from "~/lib/teardown";
import { relativeTime } from "~/lib/time";
import { ModelDataNotice } from "../../../data/versionData";
import { AddDataLink } from "../addData";
import { baseNameOf, isDeployed, modelCrumbs, nextVersion, trainBlock } from "../header";
import { liveOf } from "../makeLive";
import { scored } from "../versionState";
import { MethodCards } from "./MethodCards";
import { InstructionsRow, MAX_INSTRUCTIONS } from "./instructions";
import { MethodRow } from "./method";
import { AUTO, HeldOutWarning, fitText } from "./parts";
import { MIN_HELD_OUT, duration, startFrom } from "./recipe";
import { RunSummary, problemsOf, statusOf } from "./summary";
import { ParametersToggle, TrainingBody } from "./training";
import { type TrainRun, type TrainStart, useTrainRun } from "./useTrainRun";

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
        found.instructions = `Instructions hold up to ${count(MAX_INSTRUCTIONS)} characters; cut ${count(text.length - MAX_INSTRUCTIONS)}.`;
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

function useStart(versions: VersionInfo[], method: TrainMethod): TrainStart {
    const from = numberParam(useSearchParam("from"));
    const data = numberParam(useSearchParam("data"));
    const continued = numberParam(useSearchParam("start"));
    const source = from === null ? undefined : versions.find((item) => item.number === from);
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
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span
                        id={FIELD_IDS.data}
                        tabIndex={-1}
                        className="text-destructive outline-none"
                    >
                        Add training data first: training needs examples.
                    </span>
                    <AddDataLink slug={row.key} />
                </p>
            </FormRow>
        );
    }
    const dataset = detail.dataset_name ?? detail.dataset ?? "Data";
    return (
        <FormRow id="train-data" label="Data" align="start">
            <FormControl width="full">
                <PickSelect
                    id="train-data"
                    compact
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

function automaticMeta(run: TrainRun): string {
    if (run.pools.length === 0) {
        return "the worker that takes it plans it";
    }
    return run.pools.some((item) => item.best) ? "any pool that fits" : "too large for every pool";
}

function ComputeRow({ run, error }: { run: TrainRun; error: string | undefined }) {
    return (
        <FormRow id="train-compute" label="Pool" align="start">
            <FormControl width="full">
                <PickSelect
                    id="train-compute"
                    compact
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
                <FormError text={error} />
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
    const training = method !== "instructions";
    const SubmitIcon = training ? IconSchool : IconScript;
    const serveOnly = detail.serve_only ?? row.serve_only;
    const trained = trainingMethodOf(method);
    const form = (
        <div className={cn("flex flex-col", FORM_GROUP_GAP)}>
            <PanelSection
                icon={IconRoute}
                anchor={FIELD_IDS.method}
                title="Method"
                tip="How the new version learns. Every method is scored on the same held-out rows, and the deploy rule applies the same way."
            >
                <div className={cn("flex flex-col", FORM_ROW_GAP)}>
                    <MethodCards
                        value={method}
                        onChange={onMethod}
                        blocked={serveOnly ? serveOnly.reason : null}
                    />
                    {(trained === "dpo" || trained === "grpo") && (
                        <FormRows labels="narrow">
                            <MethodRow run={run} versions={versions} error={shownFor("method")} />
                        </FormRows>
                    )}
                </div>
            </PanelSection>
            <PanelSection icon={IconTarget} title="Task">
                <FormRows labels="narrow">
                    <DataRow row={row} detail={detail} run={run} />
                    <InstructionsRow
                        detail={detail}
                        fallback={fallback}
                        text={text}
                        error={problems.instructions}
                        onText={setText}
                    />
                </FormRows>
            </PanelSection>
            {training && (
                <PanelSection
                    icon={IconSchool}
                    title="Training"
                    tip="A preset sets every training parameter; Custom lets you set each one."
                    actions={<ParametersToggle run={run} />}
                >
                    <TrainingBody run={run} />
                </PanelSection>
            )}
            {training && (
                <PanelSection icon={IconServer} title="Compute">
                    <FormRows labels="narrow">
                        <ComputeRow run={run} error={shownFor("compute")} />
                    </FormRows>
                </PanelSection>
            )}
        </div>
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
                    <PanelSection icon={IconListDetails} title="Summary" bare>
                        <RunSummary slug={row.key} run={run} blocked={blocked} changed={changed} />
                    </PanelSection>
                }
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
                    return run.create.mutateAsync(true).catch(() => undefined);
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
                        <CreateLayoutSkeleton label="Loading the training form" />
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
    if (models.isLoading) {
        return (
            <Page>
                <PageHeaderSkeleton
                    label="Loading the model"
                    crumbs={[
                        { label: "Models", href: modelsHref() },
                        { label: name },
                        { label: "Train" },
                    ]}
                />
                <CreateLayoutSkeleton label="Loading the training form" />
            </Page>
        );
    }
    if (!row || row.kind !== "custom") {
        return (
            <Page>
                <Breadcrumbs
                    items={[
                        { label: "Models", href: modelsHref() },
                        { label: name, href: row ? modelPageHref(row.key) : undefined },
                        { label: "Train" },
                    ]}
                />
                {models.error ? (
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
