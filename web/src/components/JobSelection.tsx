import {
    IconCircleX,
    IconPlayerPause,
    IconPlayerPlay,
    IconRotate,
    IconTrash,
    IconX,
    type TablerIcon,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    type ToastOptions,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
    useToast,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import { type JobInfo, api, unwrap } from "~/api/client";
import { isActiveJob, isUnfinishedJob } from "~/api/queries";
import type { components } from "~/api/schema";
import { useCan } from "~/lib/access";
import { plural } from "~/lib/format";
import { ADMIN_JOB_REASON, TRAIN_KIND, adminOnlyJob } from "~/lib/jobs";

import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { DeleteJobsDialog, canDelete, deleteSummary, refusalSummary } from "./DeleteJobs";

type JobAction = "cancel" | "retry" | "pause" | "resume";
type JobActionResult = components["schemas"]["JobActionResult"];

const DONE: Record<JobAction, string> = {
    cancel: "Cancelled",
    retry: "Retried",
    pause: "Paused",
    resume: "Resumed",
};
const REFUSED: Record<JobAction, string> = {
    cancel: "had already finished",
    retry: "can no longer be retried",
    pause: "can no longer be paused",
    resume: "can no longer be resumed",
};
const STOPPING: Partial<Record<JobAction, (one: boolean) => string>> = {
    cancel: (one) => `Cancelling until the worker stops ${one ? "it" : "them"}`,
    pause: (one) => `Pausing until ${one ? "it saves" : "they save"} a checkpoint`,
};

export function canCancel(job: JobInfo): boolean {
    return isUnfinishedJob(job) && !job.cancel_requested;
}

export function canPause(job: JobInfo): boolean {
    return (
        job.kind === TRAIN_KIND &&
        isActiveJob(job) &&
        !job.cancel_requested &&
        !job.pause_requested &&
        !job.delete_requested
    );
}

export function canResume(job: JobInfo): boolean {
    return job.status === "paused" && !job.cancel_requested && !job.delete_requested;
}

export function canRetry(
    job: Pick<JobInfo, "status" | "deleted" | "version_deleted" | "delete_requested">,
): boolean {
    const ended = job.status === "failed" || job.status === "cancelled";
    return ended && !job.deleted && !job.version_deleted && !job.delete_requested;
}

function send(action: JobAction, jobs: JobInfo[]): Promise<JobActionResult[]> {
    const request = { body: { ids: jobs.map((job) => job.id) } };
    switch (action) {
        case "cancel":
            return unwrap(api.POST("/api/jobs/cancel", request));
        case "retry":
            return unwrap(api.POST("/api/jobs/retry", request));
        case "pause":
            return unwrap(api.POST("/api/jobs/pause", request));
        case "resume":
            return unwrap(api.POST("/api/jobs/resume", request));
    }
}

function stoppingNote(action: JobAction, stopping: number): string | undefined {
    const note = STOPPING[action];
    if (!note || stopping === 0) {
        return undefined;
    }
    const one = stopping === 1;
    return `${plural(stopping, "running job")} ${one ? "shows" : "show"} ${note(one)}.`;
}

function count(results: JobActionResult[], test: (result: JobActionResult) => boolean): number {
    return results.filter(test).length;
}

function actionSummary(action: JobAction, results: JobActionResult[]): ToastOptions {
    const done = count(results, (result) => result.done);
    const refused = count(results, (result) => !result.done && result.status !== null);
    const missing = count(results, (result) => !result.done && result.status === null);
    const stopping = count(results, (result) => result.done && result.status === "running");
    const parts = [
        done > 0
            ? `${DONE[action]} ${plural(done, "job")}`
            : `No job ${DONE[action].toLowerCase()}`,
        refused > 0 ? `${refused.toLocaleString()} ${REFUSED[action]}` : "",
        missing > 0
            ? `${missing.toLocaleString()} no longer ${missing === 1 ? "exists" : "exist"}`
            : "",
    ];
    return {
        title: parts.filter(Boolean).join("; "),
        description: stoppingNote(action, stopping),
        tone: done === results.length ? "success" : "warning",
    };
}

function cancelConfirmation(jobs: JobInfo[], run: () => Promise<unknown>): Confirmation {
    const running = jobs.filter((job) => job.status === "running").length;
    const queued = jobs.length - running;
    const parts = [
        running > 0 ? `${plural(running, "running job")} ${running === 1 ? "stops" : "stop"}` : "",
        queued > 0
            ? `${plural(queued, "queued job")} never ${queued === 1 ? "starts" : "start"}`
            : "",
    ].filter(Boolean);
    return {
        title: `Cancel ${plural(jobs.length, "job")}?`,
        description: <p>{`${parts.join("; ")}. Retry runs any of them again from the start.`}</p>,
        confirmLabel: `Cancel ${plural(jobs.length, "job")}`,
        destructive: true,
        run,
    };
}

function BulkButton({
    icon: Icon,
    label,
    jobs,
    none,
    note,
    variant = "outline",
    pending,
    onClick,
}: {
    icon: TablerIcon;
    label: string;
    jobs: JobInfo[];
    none: string;
    note?: string;
    variant?: "outline" | "destructive" | "destructive-outline";
    pending?: boolean;
    onClick: () => void;
}) {
    const button =
        jobs.length > 0 ? (
            <Button variant={variant} loading={pending} onClick={onClick}>
                <Icon aria-hidden="true" />
                <span className="tabular-nums">{`${label} ${jobs.length.toLocaleString()}`}</span>
            </Button>
        ) : (
            <span className="inline-flex">
                <Button variant={variant} disabled>
                    <Icon aria-hidden="true" />
                    {label}
                </Button>
            </span>
        );
    const tip = jobs.length > 0 ? note : none;
    if (!tip) {
        return button;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>{button}</TooltipTrigger>
            <TooltipContent className="max-w-sm whitespace-normal">{tip}</TooltipContent>
        </Tooltip>
    );
}

function JobSelectionBar({
    jobs,
    onClear,
    className,
}: {
    jobs: JobInfo[];
    onClear: () => void;
    className?: string;
}) {
    const toast = useToast();
    const client = useQueryClient();
    const can = useCan();
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const [deleting, setDeleting] = useState<JobInfo[] | null>(null);
    const mine = (job: JobInfo) => can.admin || !adminOnlyJob(job);
    const held = jobs.some((job) => !mine(job)) ? ADMIN_JOB_REASON : undefined;
    const cancellable = jobs.filter((job) => canCancel(job) && mine(job));
    const retriable = jobs.filter((job) => canRetry(job) && mine(job));
    const pausable = jobs.filter(canPause);
    const resumable = jobs.filter(canResume);
    const deletable = jobs.filter((job) => canDelete(job) && mine(job));
    const kept = jobs.filter((job) => !canDelete(job));
    const run = async (action: JobAction, targets: JobInfo[]) => {
        const results = await send(action, targets);
        toast(actionSummary(action, results));
        onClear();
        await client.invalidateQueries();
    };
    const retry = useMutation({
        mutationFn: () => run("retry", retriable),
        onError: (error) =>
            toast({ title: "Retry failed", description: error.message, tone: "destructive" }),
    });
    const pause = useMutation({
        mutationFn: () => run("pause", pausable),
        onError: (error) =>
            toast({ title: "Pause failed", description: error.message, tone: "destructive" }),
    });
    const resume = useMutation({
        mutationFn: () => run("resume", resumable),
        onError: (error) =>
            toast({ title: "Resume failed", description: error.message, tone: "destructive" }),
    });
    return (
        <div className={cn("flex min-h-8 flex-wrap items-center gap-2", className)}>
            <span className="font-medium tabular-nums">{`${jobs.length.toLocaleString()} selected`}</span>
            <Button variant="outline" onClick={onClear}>
                <IconX />
                Clear selection
            </Button>
            <div className="ml-auto flex flex-wrap items-center gap-2">
                <BulkButton
                    icon={IconRotate}
                    label="Retry"
                    jobs={retriable}
                    none={
                        held ??
                        "Only failed or cancelled jobs whose model still exists can be retried."
                    }
                    note={held}
                    pending={retry.isPending}
                    onClick={() => retry.mutate()}
                />
                <BulkButton
                    icon={IconPlayerPause}
                    label="Pause"
                    jobs={pausable}
                    none="Only queued or running training runs can be paused."
                    note="Running runs save a checkpoint and free their GPU; queued runs wait."
                    pending={pause.isPending}
                    onClick={() => pause.mutate()}
                />
                <BulkButton
                    icon={IconPlayerPlay}
                    label="Resume"
                    jobs={resumable}
                    none="Only paused training runs can be resumed."
                    note="Each continues from its checkpoint, on the machine that holds it."
                    pending={resume.isPending}
                    onClick={() => resume.mutate()}
                />
                <BulkButton
                    icon={IconCircleX}
                    label="Cancel"
                    jobs={cancellable}
                    variant="destructive-outline"
                    none={held ?? "None of the selected jobs is queued or running."}
                    note={held}
                    onClick={() =>
                        setConfirmation(
                            cancelConfirmation(cancellable, () => run("cancel", cancellable)),
                        )
                    }
                />
                <BulkButton
                    icon={IconTrash}
                    label="Delete"
                    jobs={deletable}
                    variant="destructive"
                    none={
                        held ?? (kept.length > 0 ? refusalSummary(kept) : "Select jobs to delete.")
                    }
                    note={held ?? (kept.length > 0 ? refusalSummary(kept) : undefined)}
                    onClick={() => setDeleting(jobs.filter(mine))}
                />
            </div>
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
            <DeleteJobsDialog
                chosen={deleting}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDeleted={async (results) => {
                    toast(deleteSummary(results));
                    onClear();
                    await client.invalidateQueries();
                }}
            />
        </div>
    );
}

export function useJobSelection(rows: JobInfo[], scope: string) {
    const can = useCan();
    const [selection, setSelection] = useState({ scope, ids: [] as string[] });
    const ids = can.build && selection.scope === scope ? selection.ids : [];
    const select = (next: string[]) => setSelection({ scope, ids: next });
    return {
        enabled: can.build,
        chosen: rows.filter((job) => ids.includes(String(job.id))),
        clear: () => select([]),
        grid: can.build ? { selectedIds: ids, onSelectedIdsChange: select } : {},
    };
}

export function JobToolbar({
    selection,
    children,
}: {
    selection: ReturnType<typeof useJobSelection>;
    children: ReactNode;
}) {
    const selecting = selection.chosen.length > 0;
    return (
        <div className="grid">
            <div
                className={cn(
                    "col-start-1 row-start-1 flex flex-wrap items-center gap-2",
                    selecting && "invisible",
                )}
            >
                {children}
            </div>
            {selection.enabled && (
                <JobSelectionBar
                    jobs={selection.chosen}
                    onClear={selection.clear}
                    className={cn("col-start-1 row-start-1", !selecting && "invisible")}
                />
            )}
        </div>
    );
}
