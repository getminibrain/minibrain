import { Link, cn } from "obp-ui";
import type { VersionInfo } from "~/api/client";
import { StatusText } from "~/components/models/StatusText";
import { jobLogsHref } from "~/lib/modelLinks";
import { RetryRun } from "./runControls";
import { phaseOf } from "./versionState";
import { failureReason } from "./versionStatus";

const STEPS: Record<string, string> = { train: "Training", eval: "Scoring" };

export function VersionFailure({ slug, version }: { slug: string; version: VersionInfo }) {
    const phase = phaseOf(version);
    if (phase !== "failed" && phase !== "cancelled") {
        return null;
    }
    const failed = phase === "failed";
    const job = version.job;
    const step = STEPS[job?.kind ?? ""] ?? `v${version.number}`;
    return (
        <div
            className={cn(
                "flex flex-wrap items-center justify-between gap-3 rounded-md border p-3",
                failed ? "border-destructive/40 bg-destructive-soft" : "bg-card",
            )}
        >
            <div className="flex min-w-0 max-w-3xl flex-col gap-1">
                <StatusText tone={failed ? "destructive" : "neutral"} className="font-semibold">
                    {`${step} ${failed ? "failed" : "cancelled"}`}
                </StatusText>
                <p className="break-words">
                    {failureReason(version)}
                    {job && (
                        <>
                            {" "}
                            <Link href={jobLogsHref(job)} className="text-primary hover:underline">
                                View logs
                            </Link>
                        </>
                    )}
                </p>
            </div>
            <RetryRun slug={slug} version={version} primary={failed} />
        </div>
    );
}
