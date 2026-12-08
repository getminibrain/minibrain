import { IconPlayerEject, IconRocket, IconServer } from "@tabler/icons-react";
import { Button, Link, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import { ChatPending } from "obp-ui/chat";
import { useState } from "react";
import { useRefreshPlaygroundModels, useUnloadPlaygroundModel } from "~/api/playgroundQueries";
import { useAllModels, useVersions } from "~/api/queries";
import type { components } from "~/api/schema";
import { PoolLink } from "~/components/PoolLink";
import { useCan } from "~/lib/access";
import type { Target } from "~/lib/playground";
import { bytes } from "~/lib/time";
import { DeployBaseDialog } from "../models/detail/deploy";
import { DeployVersionDialog } from "../models/detail/makeLive";

export type Standing = components["schemas"]["TargetStanding"];

const INFRASTRUCTURE = "/infrastructure/machines";

export function loadedForTrying(target: Target): boolean {
    return !target.deployed && !target.standing.kept && target.standing.state === "ready";
}

export function standingText(target: Target): string {
    const { state, pool, kept, reason, size_bytes, idle_minutes } = target.standing;
    if (state === "unavailable") {
        return `Can't load now: ${reason}`;
    }
    if (target.deployed) {
        return pool ? `Live on ${pool}` : "Live";
    }
    if (state === "ready") {
        return kept
            ? `Loaded on ${pool}`
            : `Loaded on ${pool} · unloads after ${idle_minutes} idle min`;
    }
    if (state === "loads") {
        return ["Loads on your first message", pool, size_bytes ? bytes(size_bytes) : null]
            .filter(Boolean)
            .join(" · ");
    }
    return `Loading on ${pool}`;
}

export function DeployDialog({
    target,
    open,
    onOpenChange,
}: {
    target: Target;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const rows = useAllModels();
    const refresh = useRefreshPlaygroundModels();
    const custom = target.kind === "custom";
    const versions = useVersions(custom && open ? target.key : "");
    const row = rows.data?.find((item) => item.key === target.key);
    if (!row) {
        return null;
    }
    if (!custom) {
        return (
            <DeployBaseDialog row={row} open={open} onOpenChange={onOpenChange} after={refresh} />
        );
    }
    return (
        <DeployVersionDialog
            row={row}
            versions={versions.data ?? []}
            number={open ? (target.version ?? row.current_version ?? null) : null}
            pick
            onOpenChange={onOpenChange}
        />
    );
}

export function DeployButton({ target, label }: { target: Target; label: string }) {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
                <IconRocket />
                {label}
            </Button>
            <DeployDialog target={target} open={open} onOpenChange={setOpen} />
        </>
    );
}

export function UnloadButton({ target }: { target: Target }) {
    const unload = useUnloadPlaygroundModel();
    const { pool, idle_minutes } = target.standing;
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="outline"
                    size="sm"
                    loading={unload.isPending}
                    onClick={() => unload.mutate(target.name)}
                >
                    <IconPlayerEject />
                    Unload
                </Button>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">
                {`Frees its memory on ${pool} now. Otherwise it unloads after ${idle_minutes} idle min.`}
            </TooltipContent>
        </Tooltip>
    );
}

export function CantLoadActions({ target }: { target: Target }) {
    const can = useCan();
    if (!can.build && !can.admin) {
        return null;
    }
    return (
        <div className="flex gap-2">
            {can.build && <DeployButton target={target} label="Deploy…" />}
            {can.admin && (
                <Button asChild variant="outline" size="sm">
                    <Link href={INFRASTRUCTURE}>
                        <IconServer />
                        Infrastructure
                    </Link>
                </Button>
            )}
        </div>
    );
}

export function EngineWait({
    target,
    standing,
}: { target: Target; standing: Standing | undefined }) {
    const known = standing ?? (target.standing as Standing);
    if (!known || known.state === "ready") {
        return <ChatPending />;
    }
    return <EngineWaitLine target={target} standing={known} />;
}

function EngineWaitLine({ target, standing }: { target: Target; standing: Standing }) {
    if (standing.state === "unavailable") {
        return (
            <div className="flex flex-col gap-2">
                <ChatPending>{`Can't load now: ${standing.reason}`}</ChatPending>
                <CantLoadActions target={target} />
            </div>
        );
    }
    const pool = standing.pool ? <PoolLink name={standing.pool} /> : null;
    if (standing.waiting_for === "gpu") {
        return (
            <ChatPending>
                Waiting for a free GPU on {pool} · {standing.reason}
            </ChatPending>
        );
    }
    if (standing.waiting_for === "machine") {
        return <ChatPending>Waiting for a machine in {pool} to come online</ChatPending>;
    }
    return (
        <ChatPending>
            Loading {target.model_name}… on {pool}
            {standing.fetching ? " · fetching weights" : ""}
        </ChatPending>
    );
}
