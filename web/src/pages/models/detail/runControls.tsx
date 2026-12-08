import { IconCircleX, IconPlayerPause, IconPlayerPlay, IconRotate } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, useToast } from "obp-ui";
import { type JobInfo, type VersionInfo, api, unwrap } from "~/api/client";
import { keys } from "~/api/queries";
import { canCancel, canPause, canResume } from "~/components/JobSelection";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { retry } from "./versionActions";
import { isStopped } from "./versionStatus";

export function RetryRun({
    slug,
    version,
    primary = false,
}: {
    slug: string;
    version: VersionInfo;
    primary?: boolean;
}) {
    const can = useCan();
    const client = useQueryClient();
    const toast = useToast();
    const again = useMutation({
        mutationFn: () => retry(slug, version.number),
        onSuccess: () => client.invalidateQueries(),
        onError: async (error) => {
            toast({ title: "Retry failed", description: error.message, tone: "destructive" });
            await client.invalidateQueries();
        },
    });
    if (!can.build || !isStopped(version)) {
        return null;
    }
    return (
        <Button
            variant={primary ? "default" : "outline"}
            loading={again.isPending}
            onClick={() => again.mutate()}
        >
            <IconRotate aria-hidden="true" />
            Retry
        </Button>
    );
}

const RUN_TIPS: Record<string, string> = {
    sft: "Supervised fine-tuning of a LoRA adapter: training and held-out loss per step.",
    full: "Full fine-tuning of every weight: training and held-out loss per step.",
    dpo: "Preference tuning (DPO) on pairs from accepted feedback: the preference loss per step.",
    grpo: "Reinforcement fine-tuning (GRPO) with the graders as rewards: the policy loss per step.",
};

export function runTip(version: VersionInfo): string {
    return RUN_TIPS[version.method ?? "sft"] ?? RUN_TIPS.sft;
}

function markCancelling(versions: VersionInfo[] | undefined, jobId: number) {
    return versions?.map((item) =>
        item.job?.id === jobId ? { ...item, job: { ...item.job, cancel_requested: true } } : item,
    );
}

function jobAction(job: JobInfo, action: "pause" | "resume") {
    const target = { params: { path: { job_id: job.id } } };
    return action === "pause"
        ? unwrap(api.POST("/api/jobs/{job_id}/pause", target))
        : unwrap(api.POST("/api/jobs/{job_id}/resume", target));
}

export function PauseRun({ job }: { job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const pause = useMutation({
        mutationFn: () => jobAction(job, "pause"),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canPause(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={pause.error} />
            <Button variant="outline" loading={pause.isPending} onClick={() => pause.mutate()}>
                <IconPlayerPause aria-hidden="true" />
                Pause
            </Button>
        </>
    );
}

export function ResumeRun({ job }: { job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const resume = useMutation({
        mutationFn: () => jobAction(job, "resume"),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canResume(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={resume.error} />
            <Button loading={resume.isPending} onClick={() => resume.mutate()}>
                <IconPlayerPlay aria-hidden="true" />
                Resume
            </Button>
        </>
    );
}

export function CancelRun({ slug, job }: { slug: string; job: JobInfo }) {
    const can = useCan();
    const client = useQueryClient();
    const cancel = useMutation({
        mutationFn: () =>
            unwrap(api.POST("/api/jobs/{job_id}/cancel", { params: { path: { job_id: job.id } } })),
        onMutate: () =>
            client.setQueryData<VersionInfo[]>(keys.versions(slug), (old) =>
                markCancelling(old, job.id),
            ),
        onSettled: () => client.invalidateQueries(),
    });
    if (!can.build || !canCancel(job)) {
        return null;
    }
    return (
        <>
            <ErrorLine error={cancel.error} />
            <Button
                variant="destructive-outline"
                loading={cancel.isPending}
                onClick={() => cancel.mutate()}
            >
                <IconCircleX aria-hidden="true" />
                Cancel
            </Button>
        </>
    );
}
