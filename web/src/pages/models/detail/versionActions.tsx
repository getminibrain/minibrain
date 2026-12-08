import {
    IconDots,
    IconGitCompare,
    IconLogs,
    IconRepeat,
    IconRocket,
    IconRotate,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuSub,
    DropdownMenuSubContent,
    DropdownMenuSubTrigger,
    DropdownMenuTrigger,
    useToast,
} from "obp-ui";
import { type JobInfo, type ModelRow, type VersionInfo, api, unwrap } from "~/api/client";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import { useCan } from "~/lib/access";
import { jobLogsHref, modelCompareHref, modelVersionHref, trainHref } from "~/lib/modelLinks";
import { deleteReason } from "../list/model";
import { isDeployed } from "./header";
import { canGoLive, liveBlock, liveOf, readyToDeploy, versionLabel } from "./makeLive";
import { isStopped } from "./versionStatus";

export function retry(name: string, number: number) {
    return unwrap(
        api.POST("/api/models/{name}/versions/{number}/retry", {
            params: { path: { name, number } },
        }),
    );
}

function busy(version: VersionInfo): boolean {
    return version.status === "training" || version.status === "evaluating";
}

function RowMenu({
    row,
    version,
    versions,
    job,
    onDeploy,
    onDelete,
}: {
    row: ModelRow;
    version: VersionInfo;
    versions: VersionInfo[];
    job: JobInfo | undefined;
    onDeploy: (() => void) | null;
    onDelete: () => void;
}) {
    const can = useCan();
    const router = useRouter();
    const others = versions
        .filter(
            (item) =>
                item.number !== version.number && item.status === "ready" && item.score !== null,
        )
        .sort((a, b) => b.number - a.number);
    const comparable = others.length > 0;
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`More actions for v${version.number}`}
                >
                    <IconDots />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
                {onDeploy && (
                    <DropdownMenuItem onSelect={onDeploy}>
                        <IconRocket />
                        {`Deploy v${version.number}`}
                    </DropdownMenuItem>
                )}
                <DropdownMenuSub>
                    <DropdownMenuSubTrigger disabled={!comparable}>
                        <IconGitCompare />
                        Compare with…
                    </DropdownMenuSubTrigger>
                    <DropdownMenuSubContent className="w-48">
                        {others.map((item) => (
                            <DropdownMenuItem
                                key={item.number}
                                onSelect={() =>
                                    router.history.push(
                                        modelCompareHref(
                                            row.key,
                                            Math.min(item.number, version.number),
                                            Math.max(item.number, version.number),
                                        ),
                                    )
                                }
                            >
                                {versionLabel(item)}
                                {item.current && isDeployed(row) && (
                                    <span className="ml-auto text-sm text-muted-foreground">
                                        Deployed
                                    </span>
                                )}
                            </DropdownMenuItem>
                        ))}
                    </DropdownMenuSubContent>
                </DropdownMenuSub>
                {can.build && version.kind !== "prompt" && (
                    <DropdownMenuItem
                        disabled={busy(version)}
                        onSelect={() =>
                            router.history.push(trainHref(row.key, { from: version.number }))
                        }
                    >
                        <IconRepeat />
                        Train again
                    </DropdownMenuItem>
                )}
                <DropdownMenuItem
                    disabled={!job}
                    onSelect={() => job && router.history.push(jobLogsHref(job))}
                >
                    <IconLogs />
                    {job ? `Logs · job #${job.id}` : "Logs"}
                </DropdownMenuItem>
                {can.build && (
                    <DeleteMenuItem
                        label={`Delete v${version.number}`}
                        blocked={deleteReason(version)}
                        onSelect={onDelete}
                    />
                )}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export function VersionActions({
    row,
    version,
    versions,
    job,
    onLive,
    onDelete,
}: {
    row: ModelRow;
    version: VersionInfo;
    versions: VersionInfo[];
    job: JobInfo | undefined;
    onLive: () => void;
    onDelete: () => void;
}) {
    const can = useCan();
    const router = useRouter();
    const client = useQueryClient();
    const toast = useToast();
    const again = useMutation({
        mutationFn: () => retry(row.key, version.number),
        onSuccess: async () => {
            await client.invalidateQueries();
            router.history.push(modelVersionHref(row.key, version.number));
        },
        onError: async (error) => {
            toast({ title: "Retry failed", description: error.message, tone: "destructive" });
            await client.invalidateQueries();
        },
    });
    const failed = isStopped(version);
    const live = canGoLive(row, version);
    const blocked = live ? liveBlock(row, version) : null;
    const pinned = pinnedDeploy(row, version, isDeployed(row) ? liveOf(versions) : undefined);
    return (
        <span className="relative z-10 flex items-center justify-end gap-1">
            {can.build && failed && (
                <Button
                    variant="outline"
                    size="sm"
                    loading={again.isPending}
                    onClick={() => again.mutate()}
                >
                    <IconRotate aria-hidden="true" />
                    Retry
                </Button>
            )}
            {can.build && pinned && <DeployNow onDeploy={onLive} />}
            <RowMenu
                row={row}
                version={version}
                versions={versions}
                job={job}
                onDeploy={can.build && live && !blocked && !pinned ? onLive : null}
                onDelete={onDelete}
            />
        </span>
    );
}

function pinnedDeploy(row: ModelRow, version: VersionInfo, live: VersionInfo | undefined): boolean {
    return readyToDeploy(version, live) && canGoLive(row, version) && !liveBlock(row, version);
}

function DeployNow({ onDeploy }: { onDeploy: () => void }) {
    return (
        <Button variant="outline" size="sm" onClick={onDeploy}>
            <IconRocket aria-hidden="true" />
            Deploy
        </Button>
    );
}
