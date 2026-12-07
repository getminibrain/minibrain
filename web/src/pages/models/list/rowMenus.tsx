import {
    IconArrowsLeftRight,
    IconCircleX,
    IconCopy,
    IconDots,
    IconEye,
    IconFileText,
    IconGitCompare,
    IconLayoutSidebarRight,
    IconPencil,
    IconPlayerPlay,
    IconPlug,
    IconRocket,
    IconRocketOff,
    IconRotate,
    IconSchool,
    IconTool,
    IconTrash,
} from "@tabler/icons-react";
import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import type { Abilities } from "~/lib/access";
import {
    modelCardHref,
    modelPageHref,
    modelVersionHref,
    playgroundHref,
    trainHref,
} from "~/lib/modelLinks";
import { RETRY_LABELS, REVIEW_LABEL, busyTearingDown, needsReview } from "~/lib/teardown";
import {
    type ListModel,
    canMakeLive,
    deleteReason,
    deployed,
    hrefOf,
    isDeployed,
    liveOf,
} from "./model";
import { CELL_HIT, HIT_FACE, type Handlers } from "./rowParts";

function TrainItem({
    label,
    blocked,
    onSelect,
}: {
    label: string;
    blocked: string | null;
    onSelect: () => void;
}) {
    if (!blocked) {
        return (
            <DropdownMenuItem onSelect={onSelect}>
                <IconSchool />
                {label}
            </DropdownMenuItem>
        );
    }
    return (
        <DropdownMenuItem disabled className="items-start">
            <IconSchool className="mt-0.5" />
            <span className="flex flex-col">
                <span>{label}</span>
                <span className="max-w-60 text-sm whitespace-normal text-muted-foreground">
                    {blocked}
                </span>
            </span>
        </DropdownMenuItem>
    );
}

function HealthItems({
    row,
    on,
    can,
}: {
    row: ModelRow;
    on: Handlers;
    can: Abilities;
}) {
    const manages = can.admin || row.kind === "custom";
    const fixes = (row.health?.actions ?? []).filter(
        (action) => manages && action.kind !== "remove",
    );
    const retryable = row.teardown?.state === "failed" ? row.teardown : null;
    return (
        <>
            {retryable && (manages || retryable.kind === "undeploy") && (
                <DropdownMenuItem onSelect={() => on.retryTeardown(row)}>
                    <IconRotate />
                    {needsReview(retryable) ? REVIEW_LABEL : RETRY_LABELS[retryable.kind]}
                </DropdownMenuItem>
            )}
            {fixes.map((action) => (
                <DropdownMenuItem key={action.kind} onSelect={() => on.health(row, action)}>
                    <IconTool />
                    {action.label}
                </DropdownMenuItem>
            ))}
        </>
    );
}

function CustomItems({ model, on, can }: { model: ListModel; on: Handlers; can: Abilities }) {
    const row = model.row;
    const limit = row.serve_only;
    const blocked =
        row.health?.state === "base_unusable"
            ? `Fix the base model first: ${row.health.label}`
            : (limit?.reason ?? null);
    return (
        <>
            <HealthItems row={row} on={on} can={can} />
            <DropdownMenuItem onSelect={() => on.edit(row)}>
                <IconPencil />
                Edit
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => on.duplicate(row)}>
                <IconCopy />
                Duplicate
            </DropdownMenuItem>
            <TrainItem
                label="Train"
                blocked={blocked}
                onSelect={() => on.open(trainHref(row.key))}
            />
            <DropdownMenuItem onSelect={() => on.switchBase(row, limit?.switch_to?.key ?? null)}>
                <IconArrowsLeftRight />
                {limit?.switch_to ? `Move to ${limit.switch_to.name}` : "Switch base"}
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            {isDeployed(row) && (
                <DropdownMenuItem variant="destructive" onSelect={() => on.undeploy([row])}>
                    <IconRocketOff />
                    Undeploy
                </DropdownMenuItem>
            )}
            <DropdownMenuItem
                variant="destructive"
                onSelect={() =>
                    on.remove([{ key: `custom:${row.key}`, model: row, version: null }])
                }
            >
                <IconTrash />
                Delete model and all versions
            </DropdownMenuItem>
        </>
    );
}

function moving(row: ModelRow): boolean {
    return row.kind === "base" && ["running", "queued"].includes(row.activity.state);
}

function BaseItems({ model, on, can }: { model: ListModel; on: Handlers; can: Abilities }) {
    const lead = model.row;
    const single = model.variants.length === 1;
    const ready = lead.availability.state === "available";
    const live = model.variants.filter(isDeployed);
    const transferring = model.variants.filter((row) => moving(row) && row.activity.job_id);
    return (
        <>
            {single && <HealthItems row={lead} on={on} can={can} />}
            {can.admin && single && (
                <DropdownMenuItem onSelect={() => on.edit(lead)}>
                    <IconPencil />
                    Edit
                </DropdownMenuItem>
            )}
            {ready && (
                <TrainItem
                    label="Train a model on it"
                    blocked={lead.health ? `Fix the base model first: ${lead.health.label}` : null}
                    onSelect={() => on.createFrom(lead)}
                />
            )}
            {single && ready && !lead.health && !isDeployed(lead) && (
                <DropdownMenuItem onSelect={() => on.deploy([lead])}>
                    <IconRocket />
                    Deploy
                </DropdownMenuItem>
            )}
            {can.admin &&
                single &&
                lead.activity.state === "failed" &&
                lead.availability.state === "not_downloaded" && (
                    <DropdownMenuItem onSelect={() => on.retryDownload(lead)}>
                        <IconRotate />
                        Retry download
                    </DropdownMenuItem>
                )}
            {can.admin &&
                transferring.map((row) => (
                    <DropdownMenuItem key={row.key} onSelect={() => on.cancelTransfer(row)}>
                        <IconCircleX />
                        {single ? "Cancel download" : `Cancel ${row.variant_label ?? row.name}`}
                    </DropdownMenuItem>
                ))}
            {(live.length > 0 || can.admin) && <DropdownMenuSeparator />}
            {live.length > 0 && (
                <DropdownMenuItem variant="destructive" onSelect={() => on.undeploy(live)}>
                    <IconRocketOff />
                    {single ? "Undeploy" : "Undeploy every format"}
                </DropdownMenuItem>
            )}
            {can.admin && (
                <DropdownMenuItem
                    variant="destructive"
                    onSelect={() =>
                        on.remove(
                            model.variants.map((row) => ({
                                key: `base:${row.key}`,
                                model: row,
                                version: null,
                            })),
                        )
                    }
                >
                    <IconTrash />
                    {single ? "Delete model" : "Delete model and every format"}
                </DropdownMenuItem>
            )}
        </>
    );
}

export function MenuTrigger({ label, disabled }: { label: string; disabled?: boolean }) {
    return (
        <DropdownMenuTrigger asChild>
            <button
                type="button"
                disabled={disabled}
                aria-label={label}
                className={cn(CELL_HIT, "absolute inset-0 justify-end pr-4")}
            >
                <span className={cn(HIT_FACE, "size-8")}>
                    <IconDots aria-hidden="true" className="size-4" />
                </span>
            </button>
        </DropdownMenuTrigger>
    );
}

export function ActionsCell({ pad, menu }: { pad: string; menu: ReactNode }) {
    return (
        <div
            className={cn(
                "relative z-10 -mr-4 flex items-center justify-end gap-1 self-stretch pr-4",
                pad,
            )}
        >
            {menu}
        </div>
    );
}

function ModelMenu({ model, on, can }: { model: ListModel; on: Handlers; can: Abilities }) {
    return (
        <DropdownMenu>
            <MenuTrigger
                label={`More actions for ${model.name}`}
                disabled={busyTearingDown(model.row)}
            />
            <DropdownMenuContent align="end" className="w-64">
                <DropdownMenuItem onSelect={() => on.open(hrefOf(model))}>
                    <IconEye />
                    View details
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => on.peek(model)}>
                    <IconLayoutSidebarRight />
                    Quick look
                </DropdownMenuItem>
                <UseItems model={model} on={on} />
                {can.build && model.kind === "custom" && (
                    <CustomItems model={model} on={on} can={can} />
                )}
                {can.build && model.kind === "base" && (
                    <BaseItems model={model} on={on} can={can} />
                )}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export function ModelActions({
    model,
    on,
    can,
}: { model: ListModel; on: Handlers; can: Abilities }) {
    return <ActionsCell pad="-my-3 py-3" menu={<ModelMenu model={model} on={on} can={can} />} />;
}

function UseItems({ model, on }: { model: ListModel; on: Handlers }) {
    const row = model.row;
    if (row.teardown) {
        return null;
    }
    const runnable =
        model.kind === "custom" ? row.can_test : row.availability.state === "available";
    return (
        <>
            {runnable && (
                <DropdownMenuItem onSelect={() => on.open(playgroundHref(row.key))}>
                    <IconPlayerPlay />
                    Try it
                </DropdownMenuItem>
            )}
            {deployed(model) && (
                <DropdownMenuItem onSelect={() => on.open(modelPageHref(row.key, "api"))}>
                    <IconPlug />
                    Connect
                </DropdownMenuItem>
            )}
        </>
    );
}

export function VersionMenu({
    model,
    version,
    on,
    can,
}: {
    model: ListModel;
    version: ModelVersionRow;
    on: Handlers;
    can: Abilities;
}) {
    const live = liveOf(model);
    const versus =
        live && !version.live && live.score != null && version.score != null ? live : undefined;
    const ready = version.status === "ready";
    return (
        <DropdownMenu>
            <MenuTrigger label={`More actions for ${model.name} v${version.number}`} />
            <DropdownMenuContent align="end" className="w-64">
                <DropdownMenuItem
                    onSelect={() => on.open(modelVersionHref(model.key, version.number))}
                >
                    <IconEye />
                    {`Open v${version.number}`}
                </DropdownMenuItem>
                {can.build && canMakeLive(model, version) && (
                    <DropdownMenuItem onSelect={() => on.makeLive(model, version)}>
                        <IconRocket />
                        {`Deploy v${version.number}`}
                    </DropdownMenuItem>
                )}
                {versus && (
                    <DropdownMenuItem
                        onSelect={() => on.compare(model, [versus.number, version.number])}
                    >
                        <IconGitCompare />
                        {`Compare with live v${versus.number}`}
                    </DropdownMenuItem>
                )}
                {ready && (
                    <DropdownMenuItem
                        onSelect={() => on.open(playgroundHref(`${model.key}@${version.number}`))}
                    >
                        <IconPlayerPlay />
                        {`Try ${model.key}@${version.number}`}
                    </DropdownMenuItem>
                )}
                {ready && (
                    <DropdownMenuItem
                        onSelect={() => on.open(modelCardHref(model.key, version.number))}
                    >
                        <IconFileText />
                        Model card
                    </DropdownMenuItem>
                )}
                {can.build && (
                    <DeleteMenuItem
                        label={`Delete v${version.number}`}
                        blocked={deleteReason(version)}
                        onSelect={() =>
                            on.remove([
                                {
                                    key: `custom:${model.key}@${version.number}`,
                                    model: model.row,
                                    version,
                                },
                            ])
                        }
                    />
                )}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}
