import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    type PickOption,
    PickSelect,
    useToast,
} from "obp-ui";
import { useState } from "react";
import type { ModelRow, VersionInfo } from "~/api/client";
import { api, unwrap } from "~/api/client";
import { useAllModels, usePlacement } from "~/api/queries";
import { FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { deployReady } from "~/lib/deployReady";
import { percent, points } from "~/lib/format";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";
import { GpuClassRows, NO_CHOICE, gpuBody, gpuChanged, gpuPlan } from "./gpuClass";
import { ModelAvatar, baseNameOf, isDeployed } from "./header";
import {
    PoolRow,
    ReplicasRow,
    askedReplicas,
    initialPool,
    resolvedPool,
    startingReplicas,
} from "./poolPicker";
import { unmeasured } from "./versionState";

export const SAME = 0.0005;

export function deltaOf(version: VersionInfo, live: VersionInfo | undefined): number | null {
    if (!live || live.number === version.number || live.score === null || version.score === null) {
        return null;
    }
    return version.score - live.score;
}

export function readyToDeploy(version: VersionInfo, live: VersionInfo | undefined): boolean {
    return deployReady(version, version.number === live?.number);
}

export function liveOf(versions: VersionInfo[] | undefined): VersionInfo | undefined {
    return versions?.find((version) => version.current);
}

export function isBaseline(version: Pick<VersionInfo, "kind" | "number">): boolean {
    return version.kind === "prompt" && version.number === 0;
}

export function versionLabel(version: Pick<VersionInfo, "kind" | "number">): string {
    if (version.kind === "prompt") {
        return version.number === 0 ? "v0 · Baseline" : `v${version.number} · Prompt`;
    }
    return `v${version.number}`;
}

export function liveBlock(row: ModelRow, version: VersionInfo): string | null {
    if (version.status !== "ready") {
        return "Only a ready version can be deployed.";
    }
    if (version.base_refusal) {
        return version.base_refusal;
    }
    if (!version.live_at && version.promotion && !version.promotion.passed) {
        return ruleReason(version);
    }
    if (row.teardown) {
        return row.teardown.label;
    }
    return null;
}

export function ruleReason(version: VersionInfo): string {
    const failed = version.promotion?.checks.filter((check) => !check.passed) ?? [];
    const reason =
        failed.length > 0
            ? `Doesn't meet your deploy rule: ${failed.map((check) => check.detail).join("; ")}.`
            : "Doesn't meet your deploy rule.";
    return unmeasured(version)
        ? `${reason} Add test examples or pick a dataset to score it.`
        : reason;
}

export function canGoLive(row: ModelRow, version: VersionInfo): boolean {
    const live = row.current_version === version.number && isDeployed(row);
    return !live && version.status === "ready";
}

function direction(version: VersionInfo, live: VersionInfo | undefined): string {
    if (!live || live.number === version.number) {
        return "";
    }
    const scored = live.score !== null && version.score !== null;
    const delta = scored ? (version.score ?? 0) - (live.score ?? 0) : null;
    if (version.number < live.number) {
        return `v${version.number} replaces live v${live.number}${delta === null ? "" : ` (${points(delta)})`}.`;
    }
    return delta === null
        ? `v${version.number} replaces live v${live.number}.`
        : `v${version.number} scores ${points(delta)} over live v${live.number}.`;
}

export function deployable(versions: VersionInfo[]): VersionInfo[] {
    return versions
        .filter((version) => version.status === "ready")
        .sort((left, right) => right.number - left.number);
}

function versionOptions(versions: VersionInfo[]): PickOption[] {
    return versions.map((version) => ({
        value: String(version.number),
        label: versionLabel(version),
        meta:
            [
                version.score === null ? null : percent(version.score),
                version.current ? "deployed" : null,
            ]
                .filter(Boolean)
                .join(" · ") || undefined,
    }));
}

export function ModelCard({ row }: { row: ModelRow }) {
    return (
        <div className="flex items-center gap-3 rounded-md border px-3 py-2.5">
            <ModelAvatar row={row} size="md" />
            <span className="flex min-w-0 flex-col">
                <span className="truncate font-medium">{row.name}</span>
                <span className="truncate font-mono text-sm text-muted-foreground">{row.key}</span>
            </span>
        </div>
    );
}

export function DeployVersionDialog({
    row,
    versions,
    number,
    onOpenChange,
    pick = false,
}: {
    row: ModelRow;
    versions: VersionInfo[];
    number: number | null;
    onOpenChange: (open: boolean) => void;
    pick?: boolean;
}) {
    const client = useQueryClient();
    const toast = useToast();
    const can = useCan();
    const models = useAllModels();
    const open = number !== null && can.build;
    const [picked, setPicked] = useState<number | null>(null);
    const movingTo = versions.find((item) => item.number === (picked ?? number))?.base_model;
    const rebased = Boolean(movingTo && movingTo !== row.base_model);
    const placement = usePlacement(
        row.key,
        open,
        rebased ? (movingTo ?? null) : null,
        picked ?? number,
    );
    const [pool, setPool] = useState<string | null>(null);
    const [replicas, setReplicas] = useState<number | null>(null);
    const [gpu, setGpu] = useState(NO_CHOICE);
    const chosen = picked ?? number;
    const poolValue = pool ?? initialPool(placement.data);
    const target = resolvedPool(placement.data, poolValue);
    const replicaValue =
        replicas ?? startingReplicas(placement.data, target, row.deployment.replicas);
    const version = versions.find((item) => item.number === chosen);
    const deployed = isDeployed(row);
    const live = deployed ? liveOf(versions) : undefined;
    const moving = Boolean(
        deployed && target && placement.data?.pool && target !== placement.data.pool,
    );
    const resizing = deployed && !moving && gpuChanged(placement.data, target, gpu);
    const rescaling =
        deployed && !moving && (replicaValue !== (row.deployment.replicas ?? 1) || resizing);
    const already =
        Boolean(version && live && live.number === version.number) && !moving && !rescaling;
    const blockedGpu = gpuPlan(placement.data, target, gpu)?.blocked ?? null;
    const close = (next: boolean) => {
        if (!next) {
            setPicked(null);
            setPool(null);
            setReplicas(null);
            setGpu(NO_CHOICE);
        }
        onOpenChange(next);
    };
    const choosePool = (next: string) => {
        setPool(next);
        setReplicas(null);
        setGpu(NO_CHOICE);
    };
    const promote = useMutation({
        mutationFn: (number: number) =>
            unwrap(
                api.POST("/api/models/{name}/versions/{number}/promote", {
                    params: { path: { name: row.key, number } },
                    body: {
                        pool: poolValue,
                        replicas: askedReplicas(placement.data, target, replicas, replicaValue),
                        ...gpuBody(placement.data, target, gpu),
                    },
                }),
            ),
        onSuccess: async (_, number) => {
            await client.invalidateQueries();
            close(false);
            toast({
                title: `v${number} of ${row.name}: deploy started${target ? ` on ${target}` : ""}`,
                description:
                    live && live.number !== number
                        ? `v${live.number} stays callable as ${row.key}@${live.number}.`
                        : undefined,
                tone: "success",
            });
            useResetWhenOpened(open, promote);
        },
    });
    const blocked = version && !already ? liveBlock(row, version) : null;
    const replacing = version && live && live.number !== version.number;
    return (
        <Dialog open={open} onOpenChange={close}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>
                        {pick || !version ? "Deploy" : `Deploy v${version.number}?`}
                    </DialogTitle>
                    <ModelCard row={row} />
                    {version && !already && (
                        <DialogDescription>
                            {[
                                direction(version, live),
                                `Requests to ${row.key} are answered by v${version.number} from now on.`,
                                replacing
                                    ? `v${live.number} stays callable as ${row.key}@${live.number}${rebased ? "." : ", and you can deploy it again at any time."}`
                                    : "",
                                rebased && version
                                    ? `${row.name} moves onto ${baseNameOf(models.data, version.base_model)}: new versions are made there, and versions made on its old base stay as history.`
                                    : "",
                            ]
                                .filter(Boolean)
                                .join(" ")}
                        </DialogDescription>
                    )}
                </DialogHeader>
                <FormRows labels="compact">
                    {pick && version && (
                        <FormRow id="deploy-version" label="Version">
                            <PickSelect
                                id="deploy-version"
                                compact
                                value={String(version.number)}
                                options={versionOptions(deployable(versions))}
                                onChange={(next) => setPicked(Number(next))}
                            />
                        </FormRow>
                    )}
                    <PoolRow
                        placement={placement.data}
                        value={poolValue}
                        onChange={choosePool}
                        newTab
                        suggestGguf={Boolean(version && !version.method)}
                    />
                    <ReplicasRow
                        placement={placement.data}
                        target={target}
                        value={replicaValue}
                        onChange={setReplicas}
                        newTab
                    />
                    <GpuClassRows
                        placement={placement.data}
                        target={target}
                        choice={gpu}
                        onChange={setGpu}
                        modelKey={row.key}
                    />
                </FormRows>
                {already && version && (
                    <p className="rounded-md border bg-muted px-3 py-2">
                        {`v${version.number} is deployed and answers ${row.key}.`}
                    </p>
                )}
                {blocked && (
                    <p className="rounded-md border border-warning/40 bg-warning-soft px-3 py-2">
                        {blocked}
                    </p>
                )}
                {version && !already && !blocked && version.score === null && (
                    <p>
                        <StatusText tone="warning" className="text-warning">
                            Nothing measures this version yet.
                        </StatusText>
                    </p>
                )}
                <ErrorLine error={promote.error ?? placement.error} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => close(false)}>
                        Cancel
                    </Button>
                    <Button
                        disabled={
                            !version ||
                            !target ||
                            already ||
                            Boolean(blocked) ||
                            Boolean(blockedGpu)
                        }
                        loading={promote.isPending}
                        onClick={() => version && promote.mutate(version.number)}
                    >
                        {version ? `Deploy v${version.number}` : "Deploy"}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
