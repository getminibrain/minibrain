import type { LogEntry } from "obp-ui";
import { useEffect, useState } from "react";
import { type JobEvent, type JobInfo, checkSignedIn, jobEventsUrl } from "~/api/client";

const MAX_EVENTS = 20000;
const FLUSH_MS = 250;

const KIND_NAMES: Record<string, string> = {
    train: "Train",
    eval: "Score",
    judge: "Judge",
    general: "General ability",
    download: "Download",
    import: "Import",
    verify: "Verify",
    repair: "Download or import again",
    catalog_sync: "Catalogue sync",
    export: "Export",
    reference: "Reference score",
    sql: "Run SQL",
    label: "Label",
    index_sync: "Index sync",
    names_model: "Names model",
};

const KIND_NOUNS: Record<string, string> = {
    train: "Training",
    eval: "Scoring",
    judge: "Judging",
    general: "General ability scoring",
    download: "Download",
    import: "Import",
    verify: "Verify",
    repair: "Download or import again",
    catalog_sync: "Catalogue sync",
    export: "Export",
    reference: "Reference scoring",
    sql: "SQL run",
    label: "Labelling",
    index_sync: "Index sync",
    names_model: "Names model download",
};

const KIND_GROUPS: Record<string, string> = {
    train: "Training",
    eval: "Scoring",
    judge: "Judging",
    general: "Scoring · general ability",
    download: "Downloads",
    import: "Imports",
    verify: "Verify",
    repair: "Downloads and imports again",
    catalog_sync: "Catalogue sync",
    export: "Exports",
    reference: "Reference scores",
    sql: "SQL runs",
    label: "Labelling",
    index_sync: "Index syncs",
    names_model: "Names model downloads",
};

const KIND_VERBS: Record<string, string> = {
    train: "Trains",
    eval: "Scores",
    judge: "Judges",
    general: "Scores general ability",
    download: "Downloads",
    import: "Imports",
    verify: "Verifies",
    repair: "Fetches missing or damaged files again",
    catalog_sync: "Syncs",
    export: "Exports",
    reference: "Scores a reference model",
    sql: "Runs SQL queries read-only",
    label: "Labels rows with a reference model",
    index_sync: "Syncs a model's index",
    names_model: "Downloads the names model",
};

const KIND_PURPOSES: Record<string, string> = {
    train: "Trains {version} of the model on its dataset; scoring follows.",
    eval: "Scores {version} on the model's held-out rows and test examples.",
    judge: "Has the judge model grade {version}'s answers against its rubric.",
    general:
        "Scores {version} on 600 general questions (instructions, maths, knowledge) to catch skills lost in training; runs after your own jobs.",
    download: "Downloads the base model's weights and checks their hashes.",
    import: "Imports a base model from a folder or a bucket.",
    verify: "Hashes a base model's files again to find damaged ones.",
    repair: "Fetches damaged or missing files of a base model again.",
    catalog_sync: "Reads the newest model catalogue.",
    export: "Merges {version} into full weights you can download.",
    reference: "Asks a reference model the held-out rows, to score it beside your versions.",
    sql: "Runs the model's SQL queries read-only on its database.",
    label: "Labels rows with a reference model.",
    index_sync: "Syncs the model's search index with its sources.",
    names_model: "Downloads the spaCy model Presidio finds names and places with.",
};

export const JOB_KINDS = Object.keys(KIND_NAMES);

export const MODEL_JOB_KINDS = ["train", "eval", "judge", "sql", "general"];

export const TRAIN_KIND = "train";

export const ADMIN_JOB_KINDS = [
    "download",
    "import",
    "verify",
    "repair",
    "catalog_sync",
    "names_model",
];

export const ADMIN_JOB_REASON =
    "Only an Admin retries, cancels or deletes a download, import, verify, repair, catalogue sync or names-model job, as only an Admin starts one.";

export function adminOnlyJob(job: { kind: string }): boolean {
    return ADMIN_JOB_KINDS.includes(job.kind);
}

export function kindName(kind: string): string {
    return KIND_NAMES[kind] ?? kind;
}

export function kindNoun(kind: string): string {
    return KIND_NOUNS[kind] ?? kindName(kind);
}

export function kindGroup(kind: string): string {
    return KIND_GROUPS[kind] ?? kind;
}

export function jobPurpose(job: JobInfo): string | null {
    const text = KIND_PURPOSES[job.kind];
    if (!text) {
        return null;
    }
    const version =
        job.version === null || job.version === undefined ? "the version" : `v${job.version}`;
    return text.replace("{version}", version);
}

export function kindVerb(kind: string): string {
    return KIND_VERBS[kind] ?? kindName(kind);
}

const QUALIFIED: Record<string, { name: string; noun: string; qualifier: string }> = {
    general: { name: "Score", noun: "Scoring", qualifier: "general ability" },
};

function titled(name: string, job: JobInfo, qualifier: string | undefined): string {
    const named =
        job.version === null || job.version === undefined ? name : `${name} v${job.version}`;
    return qualifier ? `${named} · ${qualifier}` : named;
}

function fetchName(job: JobInfo): string | null {
    if (job.kind !== "repair" || !job.fetched_from) {
        return null;
    }
    return job.fetched_from === "hub" ? "Download again" : "Import again";
}

export function jobTitle(job: JobInfo): string {
    const found = QUALIFIED[job.kind];
    return titled(fetchName(job) ?? found?.name ?? kindName(job.kind), job, found?.qualifier);
}

export function jobNounTitle(job: JobInfo): string {
    const found = QUALIFIED[job.kind];
    return titled(fetchName(job) ?? found?.noun ?? kindNoun(job.kind), job, found?.qualifier);
}

export function jobPageHref(id: number): string {
    return `/jobs/${id}`;
}

export function durationText(seconds: number): string {
    if (seconds < 60) {
        return `${Math.round(seconds)} s`;
    }
    const minutes = Math.round(seconds / 60);
    return minutes < 60 ? `${minutes} min` : `${(minutes / 60).toFixed(1)} h`;
}

const SMALLEST_HOURS = 0.01;

export function deviceHoursText(time: { hours: number }): string {
    if (time.hours < SMALLEST_HOURS) {
        return `< ${SMALLEST_HOURS}`;
    }
    return time.hours.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function jobDuration(job: JobInfo): string {
    const seconds = jobSeconds(job);
    return seconds < 0 ? "—" : durationText(seconds);
}

export function jobSeconds(job: JobInfo): number {
    if (!job.started_at) {
        return -1;
    }
    const end = job.finished_at ? new Date(job.finished_at).getTime() : Date.now();
    return Math.max(0, (end - new Date(job.started_at).getTime()) / 1000);
}

function sentence(text: string): string {
    return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function logEntry(event: JobEvent): LogEntry {
    const { traceback, ...fields } = event.data ?? {};
    const structured = event.kind === "event" && Object.keys(fields).length > 0;
    return {
        id: event.id,
        time: Date.parse(event.at),
        level: event.level,
        source: event.source,
        message: event.kind === "state" ? sentence(event.message) : event.message,
        fields: structured ? fields : undefined,
        detail: typeof traceback === "string" ? traceback : undefined,
    };
}

export function useJobEvents(jobId: number): LogEntry[] {
    const [entries, setEntries] = useState<LogEntry[]>([]);
    useEffect(() => {
        setEntries([]);
        let pending: LogEntry[] = [];
        let seen = 0;
        const flush = () => {
            if (pending.length === 0) {
                return;
            }
            const arrived = pending;
            pending = [];
            setEntries((previous) => [...previous, ...arrived].slice(-MAX_EVENTS));
        };
        const source = new EventSource(jobEventsUrl(jobId));
        source.onmessage = (message) => {
            const event = JSON.parse(message.data) as JobEvent;
            if (event.id > seen) {
                seen = event.id;
                pending.push(logEntry(event));
            }
        };
        const timer = window.setInterval(flush, FLUSH_MS);
        const stop = () => {
            flush();
            window.clearInterval(timer);
            source.close();
        };
        source.addEventListener("end", stop);
        source.addEventListener("signed_out", () => {
            stop();
            checkSignedIn().catch(() => undefined);
        });
        return () => {
            window.clearInterval(timer);
            source.close();
        };
    }, [jobId]);
    return entries;
}
