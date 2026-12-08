import { Badge } from "obp-ui";
import type { JobInfo } from "~/api/client";

type Variant = "success" | "info" | "approval" | "neutral" | "warning" | "destructive";

const VERSION_BADGE: Record<string, { variant: Variant; label: string }> = {
    queued: { variant: "neutral", label: "Queued" },
    training: { variant: "info", label: "Training" },
    paused: { variant: "neutral", label: "Paused" },
    evaluating: { variant: "info", label: "Scoring" },
    ready: { variant: "neutral", label: "Not deployed" },
    failed: { variant: "destructive", label: "Failed" },
    cancelled: { variant: "neutral", label: "Cancelled" },
    deleting: { variant: "neutral", label: "Deleting" },
};

const JOB_BADGE: Record<string, { variant: Variant; label: string }> = {
    queued: { variant: "neutral", label: "Queued" },
    running: { variant: "info", label: "Running" },
    paused: { variant: "neutral", label: "Paused" },
    succeeded: { variant: "success", label: "Done" },
    failed: { variant: "destructive", label: "Failed" },
    cancelled: { variant: "neutral", label: "Cancelled" },
};

export const JOB_STATUSES = ["running", "queued", "paused", "succeeded", "failed", "cancelled"];

export const VERSION_STATES = [
    "live",
    "ready",
    "evaluating",
    "training",
    "queued",
    "paused",
    "failed",
    "cancelled",
];

const BUSY = ["training", "evaluating"];

type VersionLike = { status: string; live: boolean; queued?: boolean; paused?: boolean };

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
    if (version.paused && BUSY.includes(version.status)) {
        return "paused";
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
    return <Badge variant={badge.variant}>{badge.label}</Badge>;
}

export function JobStatus({ job }: { job: JobInfo }) {
    if (job.delete_requested) {
        return <Badge variant="warning">Deleting</Badge>;
    }
    if (job.status === "running" && job.cancel_requested) {
        return <Badge variant="warning">Cancelling</Badge>;
    }
    if (job.status === "running" && job.pause_requested) {
        return <Badge variant="warning">Pausing</Badge>;
    }
    if (job.status === "queued" && job.attempt > 0 && job.error) {
        return <Badge variant="warning">Retrying</Badge>;
    }
    const badge = JOB_BADGE[job.status] ?? { variant: "neutral", label: job.status };
    return <Badge variant={badge.variant}>{badge.label}</Badge>;
}
