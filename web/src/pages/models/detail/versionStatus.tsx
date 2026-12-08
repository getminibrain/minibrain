import { Link, Tip } from "obp-ui";
import type { ModelRow, VersionInfo } from "~/api/client";
import { ProgressBar, StatusText, type Tone, percentOf } from "~/components/models/StatusText";
import { durationText } from "~/lib/jobs";
import { jobHref, modelVersionHref } from "~/lib/modelLinks";
import { isDeployed } from "./header";

export function isCancelled(version: VersionInfo): boolean {
    return version.status === "cancelled";
}

export function isStopped(version: VersionInfo): boolean {
    return version.status === "failed" || version.status === "cancelled";
}

export function finishedBeforeCancel(version: VersionInfo): boolean {
    return isCancelled(version) && (version.job?.progress ?? 0) >= 1;
}

export function cancelling(version: VersionInfo): boolean {
    const job = version.job;
    return (
        Boolean(job?.cancel_requested) && (job?.status === "running" || job?.status === "queued")
    );
}

function isPaused(version: VersionInfo): boolean {
    return version.status === "training" && version.job?.status === "paused";
}

export function pausing(version: VersionInfo): boolean {
    const job = version.job;
    return Boolean(job?.pause_requested) && job?.status === "running" && !job.cancel_requested;
}

export function failureReason(version: VersionInfo): string {
    if (finishedBeforeCancel(version)) {
        return "Finished before the cancel took effect; its result was not kept.";
    }
    if (isCancelled(version)) {
        return "Cancelled before it finished.";
    }
    return version.job?.error ?? "No reason was recorded.";
}

const IN_PROGRESS = new Set(["training", "evaluating"]);

type ShownStatus = {
    tone: Tone;
    label: string;
    active?: boolean;
    waiting?: boolean;
    progress?: number | null;
};

function jobProgress(version: VersionInfo): Pick<ShownStatus, "active" | "progress"> {
    const share = version.job?.progress ?? 0;
    return share > 0 ? { progress: percentOf(share), active: true } : { active: true };
}

function shareText(version: VersionInfo): string {
    const share = version.job?.progress ?? 0;
    const eta = version.job?.eta_seconds;
    return [
        share > 0 ? ` · ${Math.round(share * 100)}%` : "",
        eta ? ` · about ${durationText(eta)} left` : "",
    ].join("");
}

export function RunProgress({ version }: { version: VersionInfo }) {
    if (version.status !== "training" && version.status !== "evaluating") {
        return null;
    }
    if (version.job?.status === "queued" || isPaused(version)) {
        return null;
    }
    const share = version.job?.progress ?? 0;
    const label = version.status === "training" ? "Training progress" : "Scoring progress";
    return <ProgressBar value={share > 0 ? share : null} label={label} className="w-full" />;
}

export function inFlight(version: VersionInfo): boolean {
    return (
        version.status === "queued" ||
        (IN_PROGRESS.has(version.status) && !cancelling(version) && !isPaused(version))
    );
}

function activityLabel(version: VersionInfo): string {
    const name = `v${version.number}`;
    if (version.status === "queued" || version.job?.status === "queued") {
        return `Queued ${name}`;
    }
    const verb = version.status === "training" ? "Training" : "Scoring";
    const share = version.job?.progress ?? 0;
    const eta = version.job?.eta_seconds;
    return [
        `${verb} ${name}`,
        share > 0 ? `${Math.round(share * 100)}%` : null,
        eta ? `about ${durationText(eta)}` : null,
    ]
        .filter(Boolean)
        .join(" · ");
}

export function VersionActivity({ row, versions }: { row: ModelRow; versions: VersionInfo[] }) {
    const running = newestFirst(versions).filter(inFlight);
    const [shown] = running;
    if (!shown) {
        return null;
    }
    const status = versionStatus(row, shown);
    const more = running.length - 1;
    return (
        <Link
            href={modelVersionHref(row.key, shown.number)}
            className="flex min-w-0 text-inherit hover:underline"
        >
            <StatusText
                tone={status.tone}
                active={status.active}
                waiting={status.waiting}
                progress={status.progress}
                className="max-w-full min-w-0"
            >
                <span className="truncate tabular-nums">
                    {activityLabel(shown)}
                    {more > 0 && <span className="text-muted-foreground">{` · ${more} more`}</span>}
                </span>
            </StatusText>
        </Link>
    );
}

function versionStatus(row: ModelRow, version: VersionInfo): ShownStatus {
    if (version.current && row.deployment.state === "unhealthy") {
        return { tone: "destructive", label: "Down" };
    }
    if (version.current && row.deployment.state === "starting") {
        if (row.deployment.waiting_for) {
            return { tone: "warning", label: row.deployment.waiting_for.label, waiting: true };
        }
        return row.deployment.waiting
            ? { tone: "warning", label: "Waiting for a machine", waiting: true }
            : { tone: "info", label: "Deploying", active: true };
    }
    if (version.current && isDeployed(row)) {
        return { tone: "success", label: "Deployed" };
    }
    if (cancelling(version)) {
        return { tone: "warning", label: "Cancelling…", active: true };
    }
    if (pausing(version)) {
        return { tone: "warning", label: "Pausing…", active: true };
    }
    if (isPaused(version)) {
        return { tone: "neutral", label: "Paused" };
    }
    if (
        version.status === "queued" ||
        (IN_PROGRESS.has(version.status) && version.job?.status === "queued")
    ) {
        return { tone: "neutral", label: "Queued", waiting: true };
    }
    if (version.status === "training") {
        return { tone: "info", label: `Training${shareText(version)}`, ...jobProgress(version) };
    }
    if (version.status === "evaluating") {
        return { tone: "info", label: `Scoring${shareText(version)}`, ...jobProgress(version) };
    }
    if (isCancelled(version)) {
        return { tone: "neutral", label: "Cancelled" };
    }
    if (version.status === "failed") {
        return { tone: "destructive", label: "Failed" };
    }
    if (version.status === "deleting") {
        return { tone: "neutral", label: "Deleting", active: true };
    }
    if (version.live_at) {
        return { tone: "neutral", label: "Was deployed" };
    }
    return { tone: "neutral", label: "Ready" };
}

const STATUS_ORDER = [
    "Down",
    "Deployed",
    "Deploying",
    "Waiting for a machine",
    "Waiting for a free port",
    "Training",
    "Scoring",
    "Queued",
    "Pausing…",
    "Paused",
    "Cancelling…",
    "Ready",
    "Was deployed",
    "Cancelled",
    "Failed",
    "Deleting",
];

export function versionStatusRank(row: ModelRow, version: VersionInfo): number {
    const label = versionStatus(row, version).label;
    const index = STATUS_ORDER.findIndex((name) => label.startsWith(name));
    return index === -1 ? STATUS_ORDER.length : index;
}

export function VersionStatus({ row, version }: { row: ModelRow; version: VersionInfo }) {
    const status = versionStatus(row, version);
    const text = (
        <StatusText
            tone={status.tone}
            active={status.active}
            waiting={status.waiting}
            progress={status.progress}
        >
            <span className="tabular-nums">{status.label}</span>
        </StatusText>
    );
    const error = version.status === "failed" ? version.job?.error : null;
    return error ? <Tip tip={error}>{text}</Tip> : text;
}

export function RunStatus({ row, version }: { row: ModelRow; version: VersionInfo }) {
    const job = version.job;
    if (version.status === "failed" && job) {
        return (
            <Tip tip={failureReason(version)}>
                <Link href={jobHref(job)} className="hover:underline">
                    <StatusText tone={isCancelled(version) ? "neutral" : "destructive"}>
                        {`${isCancelled(version) ? "Cancelled" : "Failed"} · job #${job.id}`}
                    </StatusText>
                </Link>
            </Tip>
        );
    }
    return <VersionStatus row={row} version={version} />;
}

export function newestFirst(versions: VersionInfo[]): VersionInfo[] {
    return [...versions].sort((a, b) => b.number - a.number);
}
