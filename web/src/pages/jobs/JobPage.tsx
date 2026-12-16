import {
    IconAdjustmentsHorizontal,
    IconCircleX,
    IconDots,
    IconPlayerPause,
    IconPlayerPlay,
    IconRotate,
    IconTrash,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter, useRouterState } from "@tanstack/react-router";
import {
    Breadcrumbs,
    Button,
    type Crumb,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    Link,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    useToast,
} from "obp-ui";
import { type ReactNode, useEffect, useState } from "react";
import { type JobDetail, api, unwrap } from "~/api/client";
import { useJobMetrics, useJobUsage } from "~/api/jobPageQueries";
import { isActiveJob, useJob } from "~/api/queries";
import { rebaseHref } from "~/api/rebaseQueries";
import { CopyButton } from "~/components/CopyButton";
import { DeleteJobsDialog, deleteRefusal, deleteSummary } from "~/components/DeleteJobs";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { Facts } from "~/components/Facts";
import { JobLogsSection } from "~/components/JobLogs";
import { canCancel, canPause, canResume, canRetry } from "~/components/JobSelection";
import { WaitSection } from "~/components/JobWait";
import { ModelName } from "~/components/ModelName";
import { PageHeader, PageHeaderSkeleton } from "~/components/PageHeader";
import { PoolLink } from "~/components/PoolLink";
import {
    ErrorLine,
    Page,
    PanelColumns,
    PanelSection,
    PanelSections,
    SkeletonPanel,
    Stat,
} from "~/components/Section";
import { SkeletonFacts, SkeletonText } from "~/components/Skeletons";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import {
    ADMIN_JOB_REASON,
    MODEL_JOB_KINDS,
    TRAIN_KIND,
    adminOnlyJob,
    jobDuration,
    kindNoun,
    kindVerb,
} from "~/lib/jobs";
import {
    JOBS_PATH,
    JOB_LOGS_ID,
    TRAINING_PATH,
    jobHref,
    modelPageHref,
    modelVersionHref,
} from "~/lib/modelLinks";
import { useScrollToHash } from "~/lib/scrollToHash";
import { bytes } from "~/lib/time";
import { methodLabel } from "~/lib/trainingMethods";
import { datasetHref } from "~/pages/data/catalogue";
import { labelOf, presetChanges, recordedRun } from "../models/detail/train/recipe";
import { ProgressSection, ResultSection } from "./ProgressPanels";
import { UsageSections } from "./RunUsage";
import { LossSection } from "./TrainingPanel";
import { JobState } from "./jobCells";

type Fact = [string, ReactNode];

const LINK = "text-primary hover:underline";
const BASE_KINDS = ["download", "import", "verify", "repair"];
const JOB_SECTIONS = [JOBS_PATH, TRAINING_PATH];
const STRATEGIES: Record<string, string> = { lora: "LoRA", qlora: "QLoRA" };
const SETTING_NAMES: Record<string, string> = {
    rank: "rank",
    learning_rate: "learning rate",
    warmup: "warmup",
    scheduler: "schedule",
    dropout: "dropout",
    weight_decay: "weight decay",
    general_share: "general mix",
    epochs: "epochs",
    max_rows: "row limit",
    seq_len: "sequence length",
    strategy: "strategy",
    checkpointing: "checkpointing",
    micro_batch: "micro-batch",
};

type Setup = NonNullable<JobDetail["setup"]>;
type Training = NonNullable<Setup["training"]>;

function idOf(value: string | undefined): number | null {
    const id = Number(value);
    return value && Number.isInteger(id) && id > 0 ? id : null;
}

function sectionOf(kind: string | undefined, pathname: string) {
    const training = kind ? kind === TRAIN_KIND : pathname.startsWith(`${TRAINING_PATH}/`);
    return training
        ? { label: "Training", href: TRAINING_PATH }
        : { label: "Jobs", href: JOBS_PATH };
}

function versionName(job: JobDetail): string {
    return job.version === null || job.version === undefined ? "" : `v${job.version}`;
}

function modelLabel(job: JobDetail): string {
    return job.model_name ?? job.model ?? job.base_model_name ?? job.base_model ?? "Deleted model";
}

function baseLabel(job: JobDetail): string {
    const name = job.base_model_name ?? job.base_model ?? "a base model";
    return job.variant ? `${name} · ${job.variant}` : name;
}

function Subject({ job }: { job: JobDetail }) {
    if (job.model || job.deleted) {
        const version = versionName(job);
        if (job.deleted || !job.model) {
            return <ModelName name={`${modelLabel(job)} ${version}`.trim()} deleted />;
        }
        const model = (
            <Link href={modelPageHref(job.model)} className={LINK}>
                {modelLabel(job)}
            </Link>
        );
        if (job.kind === TRAIN_KIND && version) {
            return (
                <>
                    {model}
                    {" → "}
                    <Link href={modelPageHref(job.model, "versions")} className={LINK}>
                        {version}
                    </Link>
                </>
            );
        }
        return version ? (
            <Link href={modelPageHref(job.model, "versions")} className={LINK}>
                {`${modelLabel(job)} ${version}`}
            </Link>
        ) : (
            model
        );
    }
    if (job.base_model) {
        return (
            <Link href={modelPageHref(job.base_model)} className={LINK}>
                {baseLabel(job)}
            </Link>
        );
    }
    return <>the model catalogue</>;
}

function Context({ job }: { job: JobDetail }) {
    return (
        <span>
            {`${kindVerb(job.kind)} `}
            <Subject job={job} />
            {job.rebase !== null && job.rebase !== undefined && (
                <>
                    {" · part of "}
                    <Link href={rebaseHref(job.rebase)} className={LINK}>
                        {`rebase #${job.rebase}`}
                    </Link>
                </>
            )}
        </span>
    );
}

function HeldButton({
    icon,
    label,
    variant,
}: {
    icon: ReactNode;
    label: string;
    variant?: "outline" | "destructive-outline";
}) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="inline-flex">
                    <Button variant={variant} disabled>
                        {icon}
                        {label}
                    </Button>
                </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-sm whitespace-normal">
                {ADMIN_JOB_REASON}
            </TooltipContent>
        </Tooltip>
    );
}

function MoreActions({ job, held }: { job: JobDetail; held: boolean }) {
    const router = useRouter();
    const client = useQueryClient();
    const toast = useToast();
    const [deleting, setDeleting] = useState<JobDetail[] | null>(null);
    const refusal = held ? ADMIN_JOB_REASON : deleteRefusal(job);
    return (
        <>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button
                        variant="outline"
                        size="icon"
                        aria-label={`More actions for job #${job.id}`}
                    >
                        <IconDots />
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-64">
                    <DropdownMenuItem
                        variant="destructive"
                        disabled={refusal !== null}
                        className={refusal ? "items-start [&>svg]:mt-0.5" : undefined}
                        onSelect={() => setDeleting([job])}
                    >
                        <IconTrash />
                        <span className="flex flex-col">
                            <span>Delete job</span>
                            {refusal && (
                                <span className="text-sm whitespace-normal text-muted-foreground">
                                    {refusal}
                                </span>
                            )}
                        </span>
                    </DropdownMenuItem>
                </DropdownMenuContent>
            </DropdownMenu>
            <DeleteJobsDialog
                chosen={deleting}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDeleted={async (results) => {
                    toast(deleteSummary(results));
                    router.history.push(sectionOf(job.kind, "").href);
                    await client.invalidateQueries({ queryKey: ["jobs"] });
                }}
            />
        </>
    );
}

function Actions({ job }: { job: JobDetail }) {
    const can = useCan();
    const router = useRouter();
    const client = useQueryClient();
    const target = { params: { path: { job_id: job.id } } };
    const cancel = useMutation({
        mutationFn: () => unwrap(api.POST("/api/jobs/{job_id}/cancel", target)),
        onSettled: () => client.invalidateQueries(),
    });
    const retry = useMutation({
        mutationFn: () => unwrap(api.POST("/api/jobs/{job_id}/retry", target)),
        onSuccess: (again) => router.history.push(jobHref(again)),
        onSettled: () => client.invalidateQueries(),
    });
    const pause = useMutation({
        mutationFn: () => unwrap(api.POST("/api/jobs/{job_id}/pause", target)),
        onSettled: () => client.invalidateQueries(),
    });
    const resume = useMutation({
        mutationFn: () => unwrap(api.POST("/api/jobs/{job_id}/resume", target)),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build) {
        return null;
    }
    const held = !can.admin && adminOnlyJob(job);
    return (
        <>
            <ErrorLine error={cancel.error ?? retry.error ?? pause.error ?? resume.error} />
            {canPause(job) && (
                <Button variant="outline" loading={pause.isPending} onClick={() => pause.mutate()}>
                    <IconPlayerPause />
                    Pause
                </Button>
            )}
            {canResume(job) && (
                <Button loading={resume.isPending} onClick={() => resume.mutate()}>
                    <IconPlayerPlay />
                    Resume
                </Button>
            )}
            {canCancel(job) &&
                (held ? (
                    <HeldButton
                        icon={<IconCircleX />}
                        label="Cancel"
                        variant="destructive-outline"
                    />
                ) : (
                    <Button
                        variant="destructive-outline"
                        loading={cancel.isPending}
                        onClick={() => cancel.mutate()}
                    >
                        <IconCircleX />
                        Cancel
                    </Button>
                ))}
            {canRetry(job) &&
                (held ? (
                    <HeldButton icon={<IconRotate />} label="Retry" />
                ) : (
                    <Button loading={retry.isPending} onClick={() => retry.mutate()}>
                        <IconRotate />
                        Retry
                    </Button>
                ))}
            <MoreActions job={job} held={held} />
        </>
    );
}

function placeLabel(job: JobDetail): string {
    if (job.status === "queued" && job.checkpoint_host) {
        return "Waits for";
    }
    if (job.status === "queued" && !job.host) {
        return "Queued for";
    }
    if (job.status === "paused") {
        return job.checkpoint_host ? "Checkpoint on" : "Ran on";
    }
    return job.status === "running" ? "Runs on" : "Ran on";
}

function Checkpoint({ job }: { job: JobDetail }) {
    if (job.status === "running" && job.pause_requested) {
        return <Stat label="Checkpoint" value="Pausing after the next step" />;
    }
    if (job.resumed_from === null || job.resumed_from === undefined) {
        return null;
    }
    return <Stat label="Checkpoint" value={`Resumed from step ${count(job.resumed_from)}`} />;
}

function timedElsewhere(job: JobDetail): boolean {
    return job.kind === TRAIN_KIND && job.attempt > 0;
}

function Summary({ job }: { job: JobDetail }) {
    return (
        <div className="flex flex-wrap gap-x-10 gap-y-3">
            <Stat label="Kind" value={kindNoun(job.kind)} />
            <Stat label="Status" value={<JobState job={job} />} />
            <Stat label="Attempt" value={`${Math.max(1, job.attempt)} of ${job.max_attempts}`} />
            {(job.pool || job.host) && (
                <Stat
                    label={placeLabel(job)}
                    value={
                        <span className="font-normal">
                            {job.checkpoint_pool ? (
                                <PoolLink
                                    name={job.checkpoint_pool}
                                    machine={job.checkpoint_host}
                                />
                            ) : job.pool ? (
                                <PoolLink name={job.pool} machine={job.host} />
                            ) : (
                                <span className="font-mono">{job.host}</span>
                            )}
                        </span>
                    }
                />
            )}
            <Checkpoint job={job} />
            {job.device && (!timedElsewhere(job) || job.fallback) && (
                <Stat
                    label="Device"
                    value={
                        <span className="font-normal" title={job.fallback ?? undefined}>
                            <span className="font-mono">{job.device}</span>
                            {job.fallback && (
                                <span className="text-sm text-warning">
                                    {" "}
                                    moved from the Metal GPU
                                </span>
                            )}
                        </span>
                    }
                />
            )}
            {!timedElsewhere(job) && (
                <Stat
                    label={job.finished_at || !job.started_at ? "Duration" : "Running for"}
                    value={jobDuration(job)}
                />
            )}
            {job.trace_id && (
                <Stat
                    label="Trace ID"
                    value={
                        <span className="flex items-center gap-1 font-normal">
                            <span className="font-mono text-sm">{job.trace_id}</span>
                            <CopyButton value={job.trace_id} label="Copy trace ID" />
                        </span>
                    }
                />
            )}
        </div>
    );
}

function Failure({ job }: { job: JobDetail }) {
    if (!job.error || job.status === "succeeded") {
        return null;
    }
    const retrying = job.status === "queued";
    const retried = job.status === "running" && job.attempt > 1;
    const label = retrying
        ? "Retrying after: "
        : retried
          ? `Attempt ${job.attempt} of ${job.max_attempts} running. Attempt ${job.attempt - 1} stopped: `
          : "Failed: ";
    return (
        <div
            className={
                retrying || retried
                    ? "rounded-md border border-warning/40 bg-warning-soft px-3 py-2"
                    : "rounded-md border border-destructive/40 bg-destructive-soft px-3 py-2"
            }
        >
            <span className="font-semibold">{label}</span>
            {job.error}
        </div>
    );
}

function Serving({ job }: { job: JobDetail }) {
    if (!job.live || !job.model) {
        return null;
    }
    return (
        <div className="flex flex-wrap items-center gap-2 rounded-md border px-3 py-2">
            <StatusText tone="success" state="live">
                Serving
            </StatusText>
            <span>{`${versionName(job)} is the live version of ${modelLabel(job)}.`}</span>
            <Link href={modelPageHref(job.model, "api")} className={LINK}>
                Call it
            </Link>
        </div>
    );
}

function Figure({ children }: { children: ReactNode }) {
    return <span className="tabular-nums">{children}</span>;
}

function settingsText(training: Training): string {
    const adapter = training.strategy
        ? (STRATEGIES[training.strategy] ?? training.strategy)
        : "LoRA";
    const parts = [
        training.rank ? `${adapter} rank ${training.rank}` : adapter,
        training.epochs === null || training.epochs === undefined
            ? null
            : `${training.epochs} ${training.epochs === 1 ? "epoch" : "epochs"}`,
        training.learning_rate ? `rate ${training.learning_rate.toExponential(0)}` : null,
        training.batch ? `batch ${training.batch}` : null,
        training.precision ? training.precision.toUpperCase() : null,
    ];
    return parts.filter(Boolean).join(" · ");
}

const FITTED_LATER = "; the worker fits batch and memory when the run starts";

function changeName(name: string, after: number | null): string {
    const label = SETTING_NAMES[name] ?? name;
    if (name === "max_rows" && after !== null) {
        return `row limit ${count(after)}`;
    }
    return after === null ? label : `${label} ${after}`;
}

function changedText(training: Training): string {
    const later = training.planned ? "" : FITTED_LATER;
    const run = {
        rank: training.rank ?? null,
        epochs: training.epochs ?? null,
        learningRate: training.learning_rate ?? null,
        maxRows: training.max_rows ?? null,
        available: training.available_rows ?? null,
        overrides: training.changed,
    };
    if (!recordedRun(run)) {
        return training.changed.length === 0
            ? `The install defaults${later}.`
            : `Changed from the defaults: ${training.changed.map((name) => SETTING_NAMES[name] ?? name).join(", ")}.`;
    }
    const { basis, changes } = presetChanges(run);
    const label = labelOf(basis);
    if (changes.length === 0) {
        return `The ${label} preset${later}.`;
    }
    const names = changes.map((change) => changeName(change.key, change.after));
    return `Changed from ${label}: ${names.join(", ")}${later}.`;
}

function dataFacts(setup: Setup): Fact[] {
    if (!setup.dataset) {
        return [];
    }
    const label = setup.dataset_version
        ? `${setup.dataset} v${setup.dataset_version}`
        : setup.dataset;
    return [
        [
            "Data",
            <span key="data">
                <Link href={datasetHref(setup.dataset)} className={LINK}>
                    {label}
                </Link>
                {setup.dataset_rows ? (
                    <Figure>{` · ${count(setup.dataset_rows)} rows`}</Figure>
                ) : null}
            </span>,
        ],
    ];
}

function trainingRows(training: Training): Fact[] {
    if (training.examples === null || training.examples === undefined) {
        return [];
    }
    const held =
        training.held_out === null || training.held_out === undefined
            ? ""
            : ` · ${count(training.held_out)} held out`;
    const general = training.general_rows ? ` (${count(training.general_rows)} general)` : "";
    return [
        [
            "Training rows",
            <Figure key="rows">{`${count(training.examples)} train${general}${held}`}</Figure>,
        ],
    ];
}

function methodText(job: JobDetail, setup: Setup): string {
    if (job.kind === TRAIN_KIND) {
        return methodLabel(setup.training?.method ?? job.method);
    }
    if (job.kind === "judge") {
        return "A judge model scores each answer from 1 to 5 with a reason";
    }
    return setup.version_kind === "prompt"
        ? "Instructions only on the base, scored"
        : "The trained adapter on its base, scored";
}

function versionFacts(job: JobDetail, setup: Setup): Fact[] {
    const facts: Fact[] = [];
    const version = versionName(job);
    if (version) {
        facts.push([
            job.kind === TRAIN_KIND ? "Produces" : "Version",
            job.model && !job.deleted ? (
                <Link
                    key="version"
                    href={
                        job.version === null
                            ? modelPageHref(job.model, "versions")
                            : modelVersionHref(job.model, job.version)
                    }
                    className={LINK}
                >
                    {`${version} of ${modelLabel(job)}`}
                </Link>
            ) : (
                `${version} of ${modelLabel(job)}`
            ),
        ]);
    }
    facts.push(...dataFacts(setup));
    if (setup.base_model) {
        facts.push([
            "Base",
            <Link key="base" href={modelPageHref(setup.base_model)} className={LINK}>
                {setup.base_model_name ?? setup.base_model}
            </Link>,
        ]);
    }
    facts.push(["Method", methodText(job, setup)]);
    const training = setup.training;
    if (training) {
        facts.push([
            "Settings",
            <span key="settings">
                <Figure>{settingsText(training)}</Figure>
                <span className="block text-sm text-muted-foreground">{changedText(training)}</span>
            </span>,
        ]);
        if (training.seq_len) {
            facts.push([
                "Sequence length",
                <Figure key="seq">{`${count(training.seq_len)} tokens`}</Figure>,
            ]);
        }
        facts.push(...trainingRows(training));
    }
    return facts;
}

function baseFacts(job: JobDetail, setup: Setup): Fact[] {
    const facts: Fact[] = [];
    if (setup.base_model) {
        facts.push([
            "Model",
            <Link key="model" href={modelPageHref(setup.base_model)} className={LINK}>
                {setup.base_model_name ?? setup.base_model}
            </Link>,
        ]);
    }
    if (setup.variant) {
        facts.push(["Variant", setup.variant]);
    }
    if (setup.revision) {
        facts.push([
            "Revision",
            <span key="revision" className="font-mono text-sm">
                {setup.revision.slice(0, 12)}
            </span>,
        ]);
    }
    if (setup.size_bytes) {
        facts.push(["Size", <Figure key="size">{bytes(setup.size_bytes)}</Figure>]);
    }
    if (BASE_KINDS.includes(job.kind)) {
        facts.push(["Checks", "Every file's SHA-256 against the expected hash"]);
    }
    return facts;
}

function setupFacts(job: JobDetail): Fact[] {
    const setup = job.setup;
    if (!setup) {
        return [];
    }
    return MODEL_JOB_KINDS.includes(job.kind) ? versionFacts(job, setup) : baseFacts(job, setup);
}

function InputsSection({ job }: { job: JobDetail }) {
    const facts = setupFacts(job);
    return (
        <PanelSection
            icon={IconAdjustmentsHorizontal}
            title="Inputs"
            description="What this job ran with."
        >
            {facts.length > 0 ? (
                <Facts items={facts} />
            ) : (
                <p>
                    <Context job={job} />
                </p>
            )}
        </PanelSection>
    );
}

function JobView({ job, crumbs }: { job: JobDetail; crumbs: Crumb[] }) {
    const metrics = useJobMetrics(job.id, isActiveJob(job));
    const training = job.kind === TRAIN_KIND;
    const usage = useJobUsage(job.id, job.status, timedElsewhere(job));
    return (
        <>
            <PageHeader
                title={`Job #${job.id}`}
                crumbs={crumbs}
                caption={<Context job={job} />}
                actions={<Actions job={job} />}
            />
            <Summary job={job} />
            <Failure job={job} />
            <Serving job={job} />
            <ErrorLine error={metrics.error} onRetry={metrics.refetch} />
            <ErrorLine error={usage.error} onRetry={usage.refetch} />
            <PanelSections>
                <PanelColumns stretch>
                    <ProgressSection job={job} metrics={metrics.data} />
                    <InputsSection job={job} />
                </PanelColumns>
                {timedElsewhere(job) && usage.data && (
                    <UsageSections
                        job={job}
                        usage={usage.data}
                        peak={metrics.data?.training?.memory_bytes}
                    />
                )}
                {job.wait && <WaitSection wait={job.wait} />}
                {training && <LossSection job={job} metrics={metrics.data} />}
                {(training || job.kind === "eval") && <ResultSection job={job} />}
                <JobLogsSection key={job.id} job={job} anchor={JOB_LOGS_ID} />
            </PanelSections>
        </>
    );
}

function useCanonical(job: JobDetail | undefined, pathname: string) {
    const router = useRouter();
    const canonical = job ? jobHref(job) : null;
    const here = pathname.replace(/\/+$/, "");
    const segments = here.split("/");
    const id = idOf(segments.pop());
    const onThisJob =
        job !== undefined && id === job.id && JOB_SECTIONS.includes(segments.join("/"));
    useEffect(() => {
        if (canonical && onThisJob && here !== canonical) {
            router.history.replace(canonical);
        }
    }, [canonical, here, onThisJob, router]);
}

function JobLoading({ crumbs }: { crumbs: Crumb[] }) {
    return (
        <Page wide>
            <PageHeaderSkeleton label="Loading the job" crumbs={crumbs} />
            <PanelSections>
                <PanelColumns>
                    <SkeletonPanel>
                        <SkeletonFacts rows={5} />
                    </SkeletonPanel>
                    <SkeletonPanel>
                        <SkeletonFacts rows={5} />
                    </SkeletonPanel>
                </PanelColumns>
                <SkeletonPanel>
                    <SkeletonText lines={8} className="font-mono text-sm" />
                </SkeletonPanel>
            </PanelSections>
        </Page>
    );
}

function JobNotFound({ id, section }: { id: string; section: { label: string; href: string } }) {
    return (
        <NotFoundState
            title="Job not found"
            primary={{ label: `Go to ${section.label}`, href: section.href }}
        >
            {`There is no job #${id}. It may have been deleted.`}
        </NotFoundState>
    );
}

export function JobPage() {
    const { id } = useParams({ strict: false }) as { id?: string };
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    const jobId = idOf(id);
    const job = useJob(jobId);
    useCanonical(job.data, pathname);
    useScrollToHash(Boolean(job.data));
    const section = sectionOf(job.data?.kind, pathname);
    const crumbs = [section, { label: `Job #${id ?? ""}` }];
    if (job.data) {
        return (
            <Page wide>
                <JobView job={job.data} crumbs={crumbs} />
            </Page>
        );
    }
    if (jobId !== null && job.isLoading) {
        return <JobLoading crumbs={crumbs} />;
    }
    return (
        <Page wide>
            <Breadcrumbs items={crumbs} />
            {jobId === null ? (
                <JobNotFound id={id ?? ""} section={section} />
            ) : job.error ? (
                <QueryError
                    error={job.error}
                    retry={job.refetch}
                    notFound={<JobNotFound id={id ?? ""} section={section} />}
                />
            ) : null}
        </Page>
    );
}
