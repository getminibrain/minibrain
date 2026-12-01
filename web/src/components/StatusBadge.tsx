import { Badge } from "obp-ui";
import type { JobInfo } from "~/api/client";

type Variant = "success" | "info" | "approval" | "neutral" | "warning" | "destructive";

const VERSION_BADGE: Record<string, { variant: Variant; label: string }> = {
    queued: { variant: "neutral", label: "Queued" },
    training: { variant: "info", label: "Training" },
    evaluating: { variant: "info", label: "Scoring" },
    ready: { variant: "neutral", label: "Not deployed" },
    failed: { variant: "destructive", label: "Failed" },
    deleting: { variant: "neutral", label: "Deleting" },
};

const JOB_BADGE: Record<string, { variant: Variant; label: string }> = {
    queued: { variant: "neutral", label: "Queued" },
    running: { variant: "info", label: "Running" },
    succeeded: { variant: "success", label: "Done" },
    failed: { variant: "destructive", label: "Failed" },
    cancelled: { variant: "neutral", label: "Cancelled" },
};

export const JOB_STATUSES = ["running", "queued", "succeeded", "failed", "cancelled"];

export const VERSION_STATES = ["live", "ready", "evaluating", "training", "queued", "failed"];

const BUSY = ["training", "evaluating"];

const OUTLINED_DESTRUCTIVE = "border-destructive/40 text-destructive";

type VersionLike = { status: string; live: boolean; queued?: boolean };

function rankIn(order: string[], value: string): number {
    const index = order.indexOf(value);
    return index === -1 ? order.length : index;
}

export function jobStatusRank(status: string): number {
    return rankIn(JOB_STATUSES, status);
}

export function versionStateRank(version: VersionLike): number {
    return rankIn(VERSION_STATES, versionState(version));
}

export function jobStatusLabel(status: string): string {
    return JOB_BADGE[status]?.label ?? status;
}

export function versionState(version: VersionLike): string {
    if (version.live) {
        return "live";
    }
    return version.queued && BUSY.includes(version.status) ? "queued" : version.status;
}

export function versionStateLabel(state: string): string {
    return state === "live" ? "Live" : (VERSION_BADGE[state]?.label ?? state);
}

export function VersionState({ version }: { version: VersionLike }) {
    const state = versionState(version);
    if (state === "live") {
        return <Badge variant="success">Live</Badge>;
    }
    const badge = VERSION_BADGE[state] ?? { variant: "neutral", label: state };
    return badge.variant === "destructive" ? (
        <Badge variant="outline" className={OUTLINED_DESTRUCTIVE}>
            {badge.label}
        </Badge>
    ) : (
        <Badge variant={badge.variant}>{badge.label}</Badge>
    );
}

export function JobStatus({ job }: { job: JobInfo }) {
    if (job.delete_requested) {
        return <Badge variant="warning">Deleting</Badge>;
    }
    if (job.status === "running" && job.cancel_requested) {
        return <Badge variant="warning">Cancelling</Badge>;
    }
    if (job.status === "queued" && job.attempt > 0) {
        return <Badge variant="warning">Retrying</Badge>;
    }
    const badge = JOB_BADGE[job.status] ?? { variant: "neutral", label: job.status };
    return <Badge variant={badge.variant}>{badge.label}</Badge>;
}
