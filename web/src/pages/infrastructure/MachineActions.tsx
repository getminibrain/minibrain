import { IconPlayerPause, IconPlayerPlay, IconTrash, type TablerIcon } from "@tabler/icons-react";
import {
    Button,
    ConfirmDialog,
    StatusDot,
    type StatusDotState,
    type StatusDotTone,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import { useMachineAction } from "~/api/machineQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { RemoveMachineDialog } from "~/components/RemoveMachine";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { plural } from "~/lib/format";
import { type MachineRow, busyOf } from "./machines";

function workLeft(row: MachineRow): string {
    return [
        row.node.jobs.length > 0 ? plural(row.node.jobs.length, "job") : null,
        row.engines.length > 0 ? plural(row.engines.length, "engine") : null,
    ]
        .filter(Boolean)
        .join(" and ");
}

function drainText(row: MachineRow): string {
    return `Jobs running on ${row.node.host} finish; no new job starts there. Each engine keeps serving until another machine in pool ${row.pool.name} has its model ready, then stops. A model no other machine can take keeps serving here. Undrain to take work again.`;
}

function removeBlock(row: MachineRow): string | null {
    if (busyOf(row.node, row.engines)) {
        return `Still runs ${workLeft(row)}. Wait until they finish, then remove it.`;
    }
    if (row.node.online && row.node.state !== "draining") {
        return "Online and taking work. Drain it first.";
    }
    return null;
}

function stateOf(row: MachineRow): { tone: StatusDotTone; state: StatusDotState; text: string } {
    if (!row.node.online) {
        return {
            tone: "muted",
            state: "stopped",
            text: "Offline: it takes no work until its worker connects again.",
        };
    }
    if (row.node.state !== "draining") {
        return { tone: "success", state: "ready", text: "Takes new jobs and engines." };
    }
    return busyOf(row.node, row.engines)
        ? {
              tone: "warning",
              state: "working",
              text: `Draining: ${workLeft(row)} left. It takes no new work.`,
          }
        : {
              tone: "neutral",
              state: "stopped",
              text: "Drained: nothing runs here and it takes no new work. Safe to remove.",
          };
}

function ActionRow({
    icon: Icon,
    title,
    detail,
    destructive = false,
    children,
}: {
    icon: TablerIcon;
    title: string;
    detail: string;
    destructive?: boolean;
    children: ReactNode;
}) {
    return (
        <li className="flex items-center gap-3 px-4 py-3">
            <span
                className={cn(
                    "flex size-8 shrink-0 items-center justify-center rounded-md border",
                    destructive
                        ? "border-destructive/40 text-destructive"
                        : "bg-secondary text-muted-foreground",
                )}
            >
                <Icon aria-hidden="true" className="size-4" />
            </span>
            <span className="flex min-w-0 flex-1 flex-col">
                <span className="font-medium">{title}</span>
                <span className="text-sm text-muted-foreground">{detail}</span>
            </span>
            <span className="shrink-0">{children}</span>
        </li>
    );
}

function DrainRow({
    row,
    run,
}: { row: MachineRow; run: (next: "drain" | "undrain") => Promise<unknown> }) {
    if (row.node.state === "draining") {
        return (
            <ActionRow
                icon={IconPlayerPlay}
                title="Undrain"
                detail="Take new jobs and engines again."
            >
                <ConfirmDialog
                    trigger={
                        <Button variant="outline" size="sm">
                            <IconPlayerPlay aria-hidden="true" />
                            Undrain
                        </Button>
                    }
                    title={`Undrain ${row.node.host}?`}
                    description={`${row.node.host} takes new jobs again, and engines placed on it start there.`}
                    confirmLabel="Undrain"
                    onConfirm={() => run("undrain")}
                />
            </ActionRow>
        );
    }
    return (
        <ActionRow
            icon={IconPlayerPause}
            title="Drain"
            detail="Let what runs here finish, move its engines away and take no new work."
        >
            <ConfirmDialog
                trigger={
                    <Button variant="outline" size="sm">
                        <IconPlayerPause aria-hidden="true" />
                        Drain
                    </Button>
                }
                title={`Drain ${row.node.host}?`}
                description={drainText(row)}
                confirmLabel="Drain"
                onConfirm={() => run("drain")}
            />
        </ActionRow>
    );
}

function RemoveRow({ row, run }: { row: MachineRow; run: () => Promise<unknown> }) {
    const blocked = removeBlock(row);
    const button = (
        <>
            <IconTrash aria-hidden="true" />
            Remove
        </>
    );
    return (
        <ActionRow
            icon={IconTrash}
            title="Remove from pool"
            detail={
                blocked ??
                `It leaves pool ${row.pool.name}; run minibrain worker there again to rejoin.`
            }
            destructive
        >
            {blocked ? (
                <BlockedButton variant="destructive-outline" size="sm" reason={blocked}>
                    {button}
                </BlockedButton>
            ) : (
                <RemoveMachineDialog
                    pool={row.pool.name}
                    host={row.node.host}
                    trigger={
                        <Button variant="destructive-outline" size="sm">
                            {button}
                        </Button>
                    }
                    onConfirm={run}
                />
            )}
        </ActionRow>
    );
}

export function MachineActions({ row }: { row: MachineRow }) {
    const can = useCan();
    const action = useMachineAction(row.pool.name, row.node.host);
    if (row.node.roles.includes("coordinator")) {
        return (
            <p className="text-muted-foreground">
                The coordinator runs minibrain itself; it stays in its pool.
            </p>
        );
    }
    if (!can.admin) {
        return <p className="text-muted-foreground">An admin can drain or remove this machine.</p>;
    }
    const state = stateOf(row);
    const run = (next: "drain" | "undrain" | "remove") =>
        action.mutateAsync(next).catch(() => undefined);
    return (
        <div className="flex flex-col gap-3">
            <p className="flex items-center gap-2">
                <StatusDot
                    tone={state.tone}
                    state={state.state}
                    size="sm"
                    since={row.node.online ? null : row.node.seen_at}
                />
                <span className="text-muted-foreground">{state.text}</span>
            </p>
            <ul className="flex flex-col divide-y rounded-lg border">
                <DrainRow row={row} run={run} />
                <RemoveRow row={row} run={() => run("remove")} />
            </ul>
            <ErrorLine error={action.error} />
        </div>
    );
}
