import { IconChevronDown, IconExternalLink, IconLogs } from "@tabler/icons-react";
import {
    Button,
    Link,
    Popover,
    PopoverContent,
    PopoverTrigger,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import { Fragment, type ReactNode, type RefObject, useRef, useState } from "react";
import type { BaseModelDetail, ModelRow, VersionInfo } from "~/api/client";
import type { EngineFailure } from "~/api/engineQueries";
import { type Problem, useProblems } from "~/api/problemQueries";
import { EngineLogDialog, RetryEngineButton } from "~/components/EngineFailure";
import { PoolLink } from "~/components/PoolLink";
import { ErrorLine } from "~/components/Section";
import { When } from "~/components/When";
import type { HealthAction } from "~/components/models/HealthStatus";
import {
    ProgressBar,
    type StatusDotState,
    StatusText,
    type Tone,
    percentOf,
} from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { durationText } from "~/lib/jobs";
import { jobHref, modelPageHref, modelVersionHref } from "~/lib/modelLinks";
import { LOADING, UNLOADED, unloadedDetail, unloadedText } from "~/lib/onDemand";
import { RETRY_LABELS, REVIEW_LABEL, needsReview, retryTeardown } from "~/lib/teardown";
import { type StatusLine, baseTransferLine, variantLine } from "../list/model";
import { isDeployed } from "./header";
import { type Peers, type Phase, phaseOf } from "./versionState";
import { cancelling, pausing } from "./versionStatus";

export type StatusEntry = {
    key: string;
    tone: Tone;
    state?: StatusDotState;
    since?: string | null;
    detail?: string | null;
    text: ReactNode;
    label: string;
    short?: string;
    active?: boolean;
    waiting?: boolean;
    progress?: number | null;
    bar?: number | null;
    href?: string;
    tip?: ReactNode;
    panel?: (close: () => void) => ReactNode;
};

const TEXT_TONE: Partial<Record<Tone, string>> = {
    destructive: "text-destructive",
    neutral: "text-muted-foreground",
};

function EntryText({
    entry,
    chevron = false,
    textRef,
}: {
    entry: StatusEntry;
    chevron?: boolean;
    textRef?: RefObject<HTMLSpanElement | null>;
}) {
    return (
        <StatusText
            tone={entry.tone}
            state={entry.state}
            active={entry.active}
            waiting={entry.waiting}
            progress={entry.progress}
            since={entry.since}
            detail={entry.detail}
            className={cn("max-w-full min-w-0", TEXT_TONE[entry.tone])}
        >
            <span ref={textRef} className="min-w-0 truncate tabular-nums">
                {entry.short ? (
                    <>
                        <span className="@2xl:hidden">{entry.short}</span>
                        <span className="hidden @2xl:inline">{entry.text}</span>
                    </>
                ) : (
                    entry.text
                )}
            </span>
            {entry.bar !== undefined && (
                <ProgressBar value={entry.bar} label="Progress" className="w-16 shrink-0" />
            )}
            {chevron && <IconChevronDown aria-hidden="true" className="size-4 shrink-0" />}
        </StatusText>
    );
}

const TRIGGER =
    "flex min-w-0 rounded-sm text-left focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background";

function PanelEntry({ entry }: { entry: StatusEntry }) {
    const [open, setOpen] = useState(false);
    return (
        <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger asChild>
                <button
                    type="button"
                    aria-label={`${entry.label}: details`}
                    className={cn(TRIGGER, "hover:underline")}
                >
                    <EntryText entry={entry} chevron />
                </button>
            </PopoverTrigger>
            <PopoverContent align="end" className="w-96">
                {entry.panel?.(() => setOpen(false))}
            </PopoverContent>
        </Popover>
    );
}

function isCut(element: HTMLElement | null): boolean {
    return element !== null && element.scrollWidth > element.clientWidth;
}

function PlainEntry({ entry }: { entry: StatusEntry }) {
    const textRef = useRef<HTMLSpanElement>(null);
    const [shown, setShown] = useState<{ label: boolean } | null>(null);
    const trigger = entry.href ? (
        <Link href={entry.href} className={cn(TRIGGER, "text-inherit hover:underline")}>
            <EntryText entry={entry} textRef={textRef} />
        </Link>
    ) : entry.tip ? (
        <button type="button" className={cn(TRIGGER, "cursor-default")}>
            <EntryText entry={entry} textRef={textRef} />
        </button>
    ) : (
        <span className="flex min-w-0">
            <EntryText entry={entry} textRef={textRef} />
        </span>
    );
    return (
        <Tooltip
            open={shown !== null}
            onOpenChange={(next) => {
                const label = isCut(textRef.current) || Boolean(entry.short);
                setShown(next && (label || entry.tip) ? { label } : null);
            }}
        >
            <TooltipTrigger asChild>{trigger}</TooltipTrigger>
            <TooltipContent className="flex max-w-sm flex-col gap-1 whitespace-normal">
                {shown?.label && <span>{entry.label}</span>}
                {entry.tip && <span>{entry.tip}</span>}
            </TooltipContent>
        </Tooltip>
    );
}

function Entry({ entry }: { entry: StatusEntry }) {
    return entry.panel ? <PanelEntry entry={entry} /> : <PlainEntry entry={entry} />;
}

export function StatusStrip({
    entries,
    label,
    fill = false,
    start = false,
}: {
    entries: StatusEntry[];
    label: string;
    fill?: boolean;
    start?: boolean;
}) {
    const shortened = fill && entries.length > 1;
    return (
        <section aria-label={label} className={cn("min-w-0", fill && "@container flex-1")}>
            <div
                className={cn(
                    "flex min-w-0 items-center gap-3",
                    start ? "flex-wrap justify-start gap-y-1" : "justify-end",
                )}
            >
                {entries.map((entry, index) => (
                    <Fragment key={entry.key}>
                        {index > 0 && (
                            <span aria-hidden="true" className="h-4 w-px shrink-0 bg-border" />
                        )}
                        <Entry entry={shortened ? entry : { ...entry, short: undefined }} />
                    </Fragment>
                ))}
            </div>
        </section>
    );
}

function PanelBody({ title, children }: { title: ReactNode; children: ReactNode }) {
    return (
        <div className="flex min-w-0 flex-col gap-3">
            <p className="font-medium">{title}</p>
            {children}
        </div>
    );
}

function PanelActions({ children }: { children: ReactNode }) {
    return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

function servedVersion(row: ModelRow): string {
    return row.kind === "custom" &&
        row.current_version !== null &&
        row.current_version !== undefined
        ? ` v${row.current_version}`
        : "";
}

type Placed = Pick<StatusEntry, "text" | "label" | "short">;

function placed(row: ModelRow, verb: string, joiner: string, version: string): Placed {
    const pool = row.deployment.pool;
    const moving = row.deployment.moving_to;
    const replicas = row.deployment.replicas ?? 1;
    const many = pool && replicas > 1 ? ` · ${count(replicas)} replicas` : "";
    const head = `${verb}${version}`;
    const short = `${head}${pool ? `${joiner}${pool}` : ""}`;
    return {
        short: moving || many ? short : undefined,
        label: [
            head,
            pool ? `${joiner}${pool}` : "",
            pool && moving ? ` · moving to ${moving}` : "",
            many,
        ].join(""),
        text: (
            <>
                {head}
                {pool && (
                    <>
                        {joiner}
                        <PoolLink name={pool} align="end" />
                    </>
                )}
                {pool && moving && (
                    <>
                        {" · moving to "}
                        <PoolLink name={moving} align="end" />
                    </>
                )}
                {many}
            </>
        ),
    };
}

function said(text: string): Placed {
    return { text, label: text };
}

export type FailureHandlers = { showLog: (failure: EngineFailure) => void };

function FailurePanel({
    failure,
    title,
    close,
    handlers,
    monitoring,
}: {
    failure: EngineFailure;
    title: string;
    close: () => void;
    handlers: FailureHandlers;
    monitoring: string;
}) {
    return (
        <PanelBody title={title}>
            <div className="flex flex-col gap-1">
                <StatusText tone="destructive" className="font-medium">
                    {failure.label}
                </StatusText>
                <p className="break-words">{failure.text}</p>
                {failure.advice && <p className="text-muted-foreground">{failure.advice}</p>}
            </div>
            <PanelActions>
                <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                        close();
                        handlers.showLog(failure);
                    }}
                >
                    <IconLogs />
                    Engine log
                </Button>
                <RetryEngineButton failure={failure} />
                <Button variant="ghost" size="sm" asChild>
                    <Link href={monitoring}>
                        <IconExternalLink />
                        Monitoring
                    </Link>
                </Button>
            </PanelActions>
        </PanelBody>
    );
}

export function deploymentEntry(
    row: ModelRow,
    handlers: FailureHandlers,
    version = servedVersion(row),
): StatusEntry {
    const failure = row.deployment.failure;
    const monitoring = modelPageHref(row.key, "monitoring");
    const job = row.teardown?.jobs?.[0];
    const key = "deployment";
    switch (row.deployment.state) {
        case "running":
            return {
                key,
                tone: "success",
                state: "live",
                ...placed(row, "Deployed", " on ", version),
            };
        case "starting": {
            const waitingFor = row.deployment.waiting_for;
            if (waitingFor) {
                return {
                    key,
                    tone: "warning",
                    waiting: true,
                    ...said(waitingFor.label),
                    short: "Waiting for a free port",
                    tip: waitingFor.fix,
                };
            }
            if (failure) {
                return {
                    key,
                    tone: "warning",
                    active: true,
                    ...said(`Restarting · ${failure.label}`),
                    short: "Restarting",
                    panel: (close) => (
                        <FailurePanel
                            failure={failure}
                            title="Restarting after a failure"
                            close={close}
                            handlers={handlers}
                            monitoring={monitoring}
                        />
                    ),
                };
            }
            if (row.deployment.waiting) {
                return {
                    key,
                    tone: "warning",
                    waiting: true,
                    ...placed(row, "Waiting for a machine", " in ", ""),
                };
            }
            return {
                key,
                tone: "info",
                active: true,
                ...placed(row, row.deployment.loading ? LOADING : "Deploying", " on ", version),
            };
        }
        case "unloaded":
            return {
                key,
                tone: "neutral",
                state: "ready",
                ...said(unloadedText(row)),
                short: UNLOADED,
                tip: unloadedDetail(row),
            };
        case "unhealthy":
            return failure
                ? {
                      key,
                      tone: "destructive",
                      ...said(`Down · ${failure.label}`),
                      panel: (close) => (
                          <FailurePanel
                              failure={failure}
                              title={`${version.trim() || row.name} is down`}
                              close={close}
                              handlers={handlers}
                              monitoring={monitoring}
                          />
                      ),
                  }
                : {
                      key,
                      tone: "destructive",
                      ...said("Down · no machine is running it"),
                      href: monitoring,
                  };
        case "stopping":
            return {
                key,
                tone: "info",
                active: true,
                ...said("Undeploying"),
                href: job ? jobHref({ id: job, kind: "undeploy" }) : undefined,
            };
        case "stop_failed":
            return {
                key,
                tone: "destructive",
                ...said("Undeploy failed"),
                href: job ? jobHref({ id: job, kind: "undeploy" }) : undefined,
            };
        default:
            return { key, tone: "neutral", state: "stopped", ...said("Not deployed") };
    }
}

function versionWork(version: VersionInfo, named: boolean): StatusEntry | null {
    const name = named ? ` v${version.number}` : "";
    const phase = phaseOf(version);
    const share = version.job?.progress ?? 0;
    const eta = version.job?.eta_seconds;
    const key = `version-${version.number}`;
    if (cancelling(version)) {
        return { key, tone: "warning", active: true, ...said(`Cancelling${name}`) };
    }
    if (pausing(version)) {
        return { key, tone: "warning", active: true, ...said(`Pausing${name}`) };
    }
    if (phase === "paused") {
        return {
            key,
            tone: "neutral",
            state: "paused",
            since: version.job?.finished_at,
            ...said(`Paused${name} at ${Math.round(share * 100)}%`),
        };
    }
    if (phase === "queued" || (phase === "scoring" && version.job?.status === "queued")) {
        return {
            key,
            tone: "neutral",
            waiting: true,
            since: version.job?.created_at,
            ...said(`Queued${name}`),
        };
    }
    if (phase !== "training" && phase !== "scoring") {
        return null;
    }
    const verb = phase === "training" ? "Training" : "Scoring";
    const text = [
        `${verb}${name}`,
        share > 0 ? `${Math.round(share * 100)}%` : null,
        eta ? `about ${durationText(eta)} left` : null,
    ]
        .filter(Boolean)
        .join(" · ");
    return {
        key,
        tone: "info",
        active: true,
        progress: share > 0 ? percentOf(share) : null,
        since: version.job?.started_at,
        ...said(text),
        short: eta ? text.slice(0, text.lastIndexOf(" · ")) : undefined,
    };
}

function workEntry(row: ModelRow, versions: VersionInfo[]): StatusEntry | null {
    const running = [...versions]
        .sort((a, b) => b.number - a.number)
        .map((version) => ({ version, entry: versionWork(version, true) }))
        .filter(
            (item): item is { version: VersionInfo; entry: StatusEntry } => item.entry !== null,
        );
    const [first] = running;
    if (!first) {
        return null;
    }
    const more = running.length - 1;
    const extra = more > 0 ? ` · ${more} more` : "";
    return {
        ...first.entry,
        key: "work",
        href: modelVersionHref(row.key, first.version.number),
        label: `${first.entry.label}${extra}`,
        short: first.entry.short ? `${first.entry.short}${extra}` : undefined,
        text: (
            <>
                {first.entry.text}
                {extra && <span className="text-muted-foreground">{extra}</span>}
            </>
        ),
    };
}

function transferOf(row: ModelRow, base: BaseModelDetail | undefined): StatusLine | null {
    const line =
        row.kind === "base"
            ? variantLine(row)
            : baseTransferLine(row, base?.name ?? "its base model");
    return line?.kind === "transfer" ? line : null;
}

function transferEntry(row: ModelRow, base: BaseModelDetail | undefined): StatusEntry | null {
    const line = transferOf(row, base);
    if (!line) {
        return null;
    }
    return {
        key: "transfer",
        tone: "info",
        active: !line.waiting,
        waiting: line.waiting,
        progress: percentOf(line.progress),
        ...said(line.text),
        href: line.job ? jobHref(line.job) : undefined,
    };
}

export type ProblemHandlers = FailureHandlers & {
    runHealth?: (action: HealthAction) => void;
    healthShown?: (action: HealthAction) => boolean;
    teardown: {
        canRetry: boolean;
        onRetried: () => Promise<unknown>;
        onReview?: () => void;
    };
};

function TeardownPanel({
    row,
    handlers,
    close,
}: {
    row: ModelRow;
    handlers: ProblemHandlers;
    close: () => void;
}) {
    const [error, setError] = useState<unknown>(null);
    const [busy, setBusy] = useState(false);
    const teardown = row.teardown;
    if (!teardown) {
        return null;
    }
    const failed = teardown.state === "failed";
    const { canRetry, onRetried, onReview } = handlers.teardown;
    const retry = () => {
        setBusy(true);
        retryTeardown(row)
            .then(onRetried)
            .then(() => {
                setError(null);
                close();
            }, setError)
            .finally(() => setBusy(false));
    };
    return (
        <PanelBody title={teardown.label}>
            <p className="break-words">{teardown.detail}</p>
            <p className="text-sm text-muted-foreground">
                {`Started by ${teardown.started_by} `}
                <When value={teardown.started_at} />
            </p>
            <ErrorLine error={error} />
            {failed && canRetry && (
                <PanelActions>
                    {onReview && needsReview(teardown) ? (
                        <Button
                            size="sm"
                            onClick={() => {
                                close();
                                onReview();
                            }}
                        >
                            {REVIEW_LABEL}
                        </Button>
                    ) : (
                        <Button size="sm" loading={busy} onClick={retry}>
                            {RETRY_LABELS[teardown.kind]}
                        </Button>
                    )}
                </PanelActions>
            )}
        </PanelBody>
    );
}

function teardownEntry(row: ModelRow, handlers: ProblemHandlers): StatusEntry | null {
    const teardown = row.teardown;
    if (!teardown) {
        return null;
    }
    const failed = teardown.state === "failed";
    return {
        key: "teardown",
        tone: failed || teardown.kind === "delete" ? "destructive" : "info",
        active: !failed,
        ...said(teardown.label),
        panel: (close) => <TeardownPanel row={row} handlers={handlers} close={close} />,
    };
}

function healthEntry(row: ModelRow, handlers: ProblemHandlers): StatusEntry | null {
    const health = row.health;
    if (!health) {
        return null;
    }
    const run = handlers.runHealth;
    const actions = run ? health.actions.filter(handlers.healthShown ?? (() => true)) : [];
    return {
        key: "health",
        tone: "destructive",
        ...said(health.label),
        panel: (close) => (
            <PanelBody title={health.label}>
                <p className="break-words">{health.detail}</p>
                {actions.length > 0 && (
                    <PanelActions>
                        {actions.map((action, index) => (
                            <Button
                                key={action.kind}
                                size="sm"
                                variant={index === 0 ? "default" : "outline"}
                                onClick={() => {
                                    close();
                                    run?.(action);
                                }}
                            >
                                {action.label}
                            </Button>
                        ))}
                    </PanelActions>
                )}
            </PanelBody>
        ),
    };
}

const COVERED = new Set<Problem["kind"]>(["model_down", "model_waiting"]);

const PROBLEM_WORDS: Record<Problem["kind"], string> = {
    audit_chain_broken: "Audit log broken",
    siem_behind: "SIEM behind",
    model_down: "Down",
    model_waiting: "Waiting for a port",
    engine_failed: "An engine failed",
    disk_low: "Disk nearly full",
    version_mismatch: "Version mismatch",
    shared_machine: "Shared machine",
    training_failed: "Training failed",
    machine_offline: "Machine offline",
    live_score_gap: "Scores lower live",
    coordinator_short: "Coordinator short",
};

const SEVERITY_TONE: Record<Problem["severity"], Tone> = {
    critical: "destructive",
    warning: "warning",
    info: "info",
};

function ProblemRow({
    problem,
    close,
    handlers,
}: {
    problem: Problem;
    close: () => void;
    handlers: FailureHandlers;
}) {
    const failure = problem.failure;
    return (
        <li className="flex min-w-0 flex-col gap-1.5 py-2 first:pt-0 last:pb-0">
            <StatusText
                tone={SEVERITY_TONE[problem.severity]}
                className="min-w-0 whitespace-normal"
            >
                <span className="break-words">{problem.text}</span>
            </StatusText>
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1 pl-5 text-sm">
                {problem.since && (
                    <span className="text-muted-foreground">
                        <When value={problem.since} />
                    </span>
                )}
                {failure && (
                    <button
                        type="button"
                        className="text-primary hover:underline"
                        onClick={() => {
                            close();
                            handlers.showLog(failure);
                        }}
                    >
                        Engine log
                    </button>
                )}
                <Link href={problem.href} className="text-primary hover:underline">
                    Open
                </Link>
            </span>
        </li>
    );
}

function worstTone(problems: Problem[]): Tone {
    if (problems.some((problem) => problem.severity === "critical")) {
        return "destructive";
    }
    return problems.some((problem) => problem.severity === "warning") ? "warning" : "info";
}

function problemsEntry(problems: Problem[], handlers: FailureHandlers): StatusEntry | null {
    const shown = problems.filter((problem) => !COVERED.has(problem.kind));
    if (shown.length === 0) {
        return null;
    }
    const text =
        shown.length === 1 ? PROBLEM_WORDS[shown[0].kind] : `${count(shown.length)} problems`;
    return {
        key: "problems",
        tone: worstTone(shown),
        ...said(text),
        panel: (close) => (
            <ul className="flex flex-col divide-y">
                {shown.map((problem) => (
                    <ProblemRow
                        key={problem.id}
                        problem={problem}
                        close={close}
                        handlers={handlers}
                    />
                ))}
            </ul>
        ),
    };
}

function present(entries: (StatusEntry | null)[]): StatusEntry[] {
    return entries.filter((entry): entry is StatusEntry => entry !== null);
}

export function ModelStatus({
    row,
    base,
    versions,
    handlers,
}: {
    row: ModelRow;
    base: BaseModelDetail | undefined;
    versions: VersionInfo[];
    handlers: Omit<ProblemHandlers, "showLog">;
}) {
    const [log, setLog] = useState<EngineFailure | null>(null);
    const problems = useProblems({ scope: "model", model: row.key });
    const all = { ...handlers, showLog: setLog };
    const teardown = row.teardown?.state === "failed" ? teardownEntry(row, all) : null;
    const tearing =
        row.teardown && row.teardown.state !== "failed" ? teardownEntry(row, all) : null;
    const entries = present([
        healthEntry(row, all),
        teardown,
        problemsEntry(problems.data ?? [], all),
        tearing,
        transferEntry(row, base),
        workEntry(row, versions),
        deploymentEntry(row, all),
    ]);
    return (
        <>
            <StatusStrip entries={entries} label={`${row.name} status`} start />
            {log && (
                <EngineLogDialog
                    failure={log}
                    open
                    onOpenChange={(open) => !open && setLog(null)}
                />
            )}
        </>
    );
}

function phaseEntry(version: VersionInfo, phase: Phase): StatusEntry | null {
    const work = versionWork(version, false);
    if (work) {
        const running = phase === "training" || phase === "scoring";
        const queued = version.job?.status === "queued";
        const moving = running && !queued && !cancelling(version) && !pausing(version);
        return moving ? { ...work, bar: version.job?.progress || null } : work;
    }
    const key = "phase";
    if (phase === "failed") {
        return {
            key,
            tone: "destructive",
            state: "failed",
            since: version.job?.finished_at,
            detail: version.job?.error,
            ...said("Failed"),
        };
    }
    if (phase === "cancelled") {
        return {
            key,
            tone: "neutral",
            state: "stopped",
            since: version.job?.finished_at,
            ...said("Cancelled"),
        };
    }
    if (phase === "deleting") {
        return { key, tone: "neutral", active: true, ...said("Deleting") };
    }
    return null;
}

function readyEntry(version: VersionInfo): StatusEntry {
    return version.live_at
        ? { key: "phase", tone: "neutral", state: "stopped", ...said("Was deployed") }
        : { key: "phase", tone: "neutral", state: "ready", ...said("Ready") };
}

export function VersionStatusStrip({
    row,
    version,
    peers,
}: {
    row: ModelRow;
    version: VersionInfo;
    peers: Peers;
}) {
    const [log, setLog] = useState<EngineFailure | null>(null);
    const phase = phaseOf(version);
    const live = peers.isLive && isDeployed(row);
    const work = phaseEntry(version, phase);
    const entries = present([
        work,
        live ? deploymentEntry(row, { showLog: setLog }, "") : null,
        !work && !live && phase === "ready" ? readyEntry(version) : null,
    ]);
    return (
        <>
            <StatusStrip entries={entries} label={`v${version.number} status`} start />
            {log && (
                <EngineLogDialog
                    failure={log}
                    open
                    onOpenChange={(open) => !open && setLog(null)}
                />
            )}
        </>
    );
}
