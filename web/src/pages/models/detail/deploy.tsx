import {
    IconChevronDown,
    IconPlayerPlay,
    IconPlug,
    IconRocket,
    IconRocketOff,
    IconSchool,
    IconSquarePlus,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    Link,
    Tip,
    useToast,
} from "obp-ui";
import { useState } from "react";
import type { BaseModelDetail, ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { keys, usePlacement } from "~/api/queries";
import { FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { ConnectDialog } from "~/components/keys/ConnectDialog";
import { useCan } from "~/lib/access";
import { modelPageHref, playgroundHref, trainHref } from "~/lib/modelLinks";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";
import { busyTearingDown, setDeployed } from "~/lib/teardown";
import { RebaseButton } from "../../rebases/RebaseButton";
import { ConfirmAction, type Confirmation, useModelsRefresh } from "../dialogs";
import { AddDataButton } from "./addData";
import { GpuClassRows, NO_CHOICE, gpuBody, gpuChanged, gpuPlan } from "./gpuClass";
import {
    DeploymentStatus,
    deployBlock,
    deployConfirmation,
    isDeployed,
    needsData,
    trainBlock,
} from "./header";
import { DeployVersionDialog, ModelCard, deployable } from "./makeLive";
import {
    PoolRow,
    ReplicasRow,
    askedReplicas,
    initialPool,
    replicasText,
    resolvedPool,
    startingReplicas,
} from "./poolPicker";

const IN_FLIGHT: Record<string, string> = {
    training: "is training",
    evaluating: "is being scored",
};

function notReadyYet(versions: VersionInfo[]): string {
    const latest = [...versions].sort((left, right) => right.number - left.number)[0];
    const doing = latest ? IN_FLIGHT[latest.status] : undefined;
    return latest && doing
        ? `v${latest.number} ${doing}. It can be deployed once it is scored.`
        : "Nothing to deploy yet: no version has finished scoring.";
}

function startingVersion(row: ModelRow, versions: VersionInfo[]): number | null {
    const ready = deployable(versions);
    const current = ready.find((version) => version.number === row.current_version);
    if (current) {
        return current.number;
    }
    const scored = ready.filter((version) => version.score !== null);
    const best = scored.sort((left, right) => (right.score ?? 0) - (left.score ?? 0))[0];
    return (best ?? ready[0])?.number ?? null;
}

export function DeployBaseDialog({
    row,
    open,
    onOpenChange,
    after,
}: {
    row: ModelRow;
    open: boolean;
    onOpenChange: (open: boolean) => void;
    after: () => Promise<unknown>;
}) {
    const toast = useToast();
    const placement = usePlacement(row.key, open);
    const [pool, setPool] = useState<string | null>(null);
    const [replicas, setReplicas] = useState<number | null>(null);
    const [gpu, setGpu] = useState(NO_CHOICE);
    const poolValue = pool ?? initialPool(placement.data);
    const target = resolvedPool(placement.data, poolValue);
    const replicaValue =
        replicas ?? startingReplicas(placement.data, target, row.deployment.replicas);
    const deployed = isDeployed(row);
    const moving = Boolean(deployed && target && target !== placement.data?.pool);
    const resizing = deployed && !moving && gpuChanged(placement.data, target, gpu);
    const rescaling =
        deployed && !moving && (replicaValue !== (row.deployment.replicas ?? 1) || resizing);
    const blockedGpu = gpuPlan(placement.data, target, gpu)?.blocked ?? null;
    const close = (next: boolean) => {
        if (!next) {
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
    const deploy = useMutation({
        mutationFn: () =>
            setDeployed(
                row,
                true,
                poolValue,
                askedReplicas(placement.data, target, replicas, replicaValue),
                gpuBody(placement.data, target, gpu),
            ),
        onSuccess: async () => {
            await after();
            close(false);
            toast({
                title: `${row.name}: deploy started${target ? ` on ${target}` : ""}`,
                tone: "success",
            });
            useResetWhenOpened(open, deploy);
        },
    });
    return (
        <Dialog open={open} onOpenChange={close}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>
                        {deployed ? `Deploy ${row.name}` : `Deploy ${row.name}?`}
                    </DialogTitle>
                    <ModelCard row={row} />
                    {!deployed && (
                        <DialogDescription>
                            It becomes callable as <span className="font-mono">{row.key}</span>.
                        </DialogDescription>
                    )}
                </DialogHeader>
                {deployed && (
                    <p className="rounded-md border bg-muted px-3 py-2">
                        <DeploymentStatus row={row} />
                    </p>
                )}
                <FormRows labels="compact">
                    <PoolRow
                        placement={placement.data}
                        value={poolValue}
                        onChange={choosePool}
                        newTab
                        suggestGguf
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
                <ErrorLine error={deploy.error ?? placement.error} />
                <DialogFooter>
                    {deployed ? (
                        <Button variant="outline" asChild>
                            <Link
                                href={`${modelPageHref(row.key, "settings")}#deployment`}
                                onClick={() => close(false)}
                            >
                                Undeploy in Settings
                            </Link>
                        </Button>
                    ) : (
                        <Button variant="outline" onClick={() => close(false)}>
                            Cancel
                        </Button>
                    )}
                    {deployed && !moving && !rescaling ? (
                        <Button onClick={() => close(false)}>Done</Button>
                    ) : (
                        <Button
                            disabled={!target || Boolean(blockedGpu)}
                            loading={deploy.isPending}
                            onClick={() => deploy.mutate()}
                        >
                            {moving
                                ? `Move to ${target}`
                                : resizing
                                  ? "Apply GPU class"
                                  : rescaling
                                    ? `Run ${replicasText(replicaValue)}`
                                    : `Deploy ${row.name}`}
                        </Button>
                    )}
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

function DeployButton({
    row,
    base,
    versions,
}: {
    row: ModelRow;
    base: BaseModelDetail | undefined;
    versions: VersionInfo[];
}) {
    const client = useQueryClient();
    const refresh = useModelsRefresh();
    const [number, setNumber] = useState<number | null>(null);
    const [showing, setShowing] = useState(false);
    const custom = row.kind === "custom";
    const deployed = isDeployed(row);
    const starting = custom ? startingVersion(row, versions) : null;
    const blocked = custom
        ? (deployBlock(row, base) ?? (starting === null ? notReadyYet(versions) : null))
        : deployed
          ? null
          : deployBlock(row, base);
    const reload = async () => {
        await refresh();
        await client.invalidateQueries({ queryKey: keys.modelPage(row.key) });
    };
    const open = () => {
        if (custom) {
            setNumber(starting);
        } else {
            setShowing(true);
        }
    };
    return (
        <>
            <Tip tip={blocked}>
                <Button variant="outline" disabled={Boolean(blocked)} onClick={open}>
                    <IconRocket />
                    Deploy
                </Button>
            </Tip>
            {custom ? (
                <DeployVersionDialog
                    row={row}
                    versions={versions}
                    number={number}
                    pick
                    onOpenChange={(next) => !next && setNumber(null)}
                />
            ) : (
                <DeployBaseDialog
                    row={row}
                    open={showing}
                    onOpenChange={setShowing}
                    after={reload}
                />
            )}
        </>
    );
}

function UseMenu({ row }: { row: ModelRow }) {
    const router = useRouter();
    const [connecting, setConnecting] = useState(false);
    return (
        <>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button variant="outline">
                        <IconPlayerPlay />
                        Use
                        <IconChevronDown aria-hidden="true" />
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-48">
                    <DropdownMenuItem
                        disabled={!row.can_test}
                        onSelect={() => router.history.push(playgroundHref(row.key))}
                    >
                        <IconPlayerPlay />
                        Playground
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => setConnecting(true)}>
                        <IconPlug />
                        Connect
                    </DropdownMenuItem>
                </DropdownMenuContent>
            </DropdownMenu>
            <ConnectDialog row={row} open={connecting} onOpenChange={setConnecting} />
        </>
    );
}

function TrainButton({
    row,
    detail,
    base,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    base: BaseModelDetail | undefined;
}) {
    const router = useRouter();
    if (needsData(row, detail, base)) {
        return <AddDataButton slug={row.key} />;
    }
    const found = trainBlock(row, detail, base);
    const serveOnly = detail?.serve_only ?? row.serve_only;
    const promptOnly = Boolean(serveOnly) && found === serveOnly?.reason;
    const blocked = promptOnly ? null : found;
    return (
        <Tip tip={promptOnly ? `${found} Instructions only.` : blocked}>
            <Button
                variant="outline"
                disabled={Boolean(blocked)}
                onClick={() =>
                    router.history.push(
                        trainHref(row.key, promptOnly ? { method: "instructions" } : {}),
                    )
                }
            >
                <IconSchool />
                Train
            </Button>
        </Tip>
    );
}

function UndeployButton({ row }: { row: ModelRow }) {
    const client = useQueryClient();
    const refresh = useModelsRefresh();
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const busy = busyTearingDown(row) ? (row.teardown?.label ?? "Busy") : null;
    const reload = async () => {
        await refresh();
        await client.invalidateQueries({ queryKey: keys.modelPage(row.key) });
    };
    return (
        <>
            <Tip tip={busy}>
                <Button
                    variant="outline"
                    disabled={Boolean(busy)}
                    onClick={() => setConfirmation(deployConfirmation(row, true, reload))}
                >
                    <IconRocketOff />
                    Undeploy
                </Button>
            </Tip>
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </>
    );
}

export function ModelActions({
    row,
    detail,
    base,
    versions,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    base: BaseModelDetail | undefined;
    versions: VersionInfo[];
}) {
    const can = useCan();
    if (!can.build) {
        return <UseMenu row={row} />;
    }
    return (
        <>
            {row.kind === "custom" ? (
                <TrainButton row={row} detail={detail} base={base} />
            ) : (
                <>
                    <Button variant="outline" asChild>
                        <Link href={`/models/new?base=${encodeURIComponent(row.key)}`}>
                            <IconSquarePlus />
                            Create custom model
                        </Link>
                    </Button>
                    <RebaseButton row={row} base={base} />
                </>
            )}
            <DeployButton row={row} base={base} versions={versions} />
            {isDeployed(row) && <UndeployButton row={row} />}
            <UseMenu row={row} />
        </>
    );
}
