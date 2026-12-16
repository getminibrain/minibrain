import { Link, type PickOption, PickSelect } from "obp-ui";
import type { ReactNode } from "react";
import type { FasterOnCpu, Placement, PoolPlacement } from "~/api/client";
import { FormRow } from "~/components/FormRows";
import { NewTabIcon, useNewTab } from "~/components/NewTab";
import { PoolLink } from "~/components/PoolLink";
import { modelPageHref } from "~/lib/modelLinks";
import { discoverModelHref } from "~/lib/modelsSearch";
import { bytes } from "~/lib/time";
import { gigabytes } from "../baseOptions";

export const AUTO_POOL = "auto";

function shareText(pool: PoolPlacement): string | null {
    const { needed_bytes, available_bytes, each_bytes, gpus } = pool.fit;
    if (available_bytes === null) {
        return null;
    }
    if (gpus && gpus > 1) {
        return `${gigabytes(each_bytes ?? needed_bytes)} of ${gigabytes(available_bytes)} GB on each of ${gpus} GPUs`;
    }
    return `${gigabytes(needed_bytes)} of ${gigabytes(available_bytes)} GB`;
}

export const NOT_SERVING = "Not used for serving";

export function servesHere(pool: PoolPlacement, current?: string | null): boolean {
    return !pool.refused || pool.name === current;
}

export function fitText(pool: PoolPlacement): string {
    if (pool.refused) {
        return NOT_SERVING;
    }
    if (pool.fit.level === "insufficient") {
        return "Too small";
    }
    if (pool.machines === 0) {
        return "No machine online";
    }
    const share = shareText(pool);
    if (share === null) {
        return `Needs ${bytes(pool.fit.needed_bytes)}`;
    }
    return pool.fit.level === "limited" ? `Tight · ${share}` : `Runs · ${share}`;
}

function needsText(pool: PoolPlacement | undefined): string | null {
    if (!pool) {
        return null;
    }
    if (pool.machines === 0) {
        return "waits for a machine to come online";
    }
    const share = shareText(pool);
    return share ? `needs ${share}` : `needs ${bytes(pool.fit.needed_bytes)}`;
}

export function resolvedPool(placement: Placement | undefined, value: string): string | null {
    if (value !== AUTO_POOL) {
        return value;
    }
    const stays = placement?.pool && !placement.pinned;
    return stays ? placement.pool : (placement?.automatic ?? null);
}

export function initialPool(placement: Placement | undefined): string {
    return placement?.pool && placement.pinned ? placement.pool : AUTO_POOL;
}

function options(placement: Placement): PickOption[] {
    const where = resolvedPool(placement, AUTO_POOL);
    const auto: PickOption = {
        value: AUTO_POOL,
        label: where ? `Automatic · ${where}` : "Automatic",
        meta: where ? undefined : "Fits nowhere",
        disabled: !where,
    };
    return [
        auto,
        ...placement.pools.map((pool, index) => ({
            value: pool.name,
            label: pool.name,
            meta: fitText(pool),
            description: pool.description ?? undefined,
            disabled: pool.fit.level === "insufficient" || !servesHere(pool, placement.pool),
            separated: index === 0,
        })),
    ];
}

function FasterOnCpuLine({ found, newTab }: { found: FasterOnCpu; newTab: boolean }) {
    const opens = useNewTab(newTab);
    const href = found.installed ? modelPageHref(found.key) : discoverModelHref(found.catalog_id);
    return (
        <span className="text-sm text-muted-foreground">
            {"Runs faster on a CPU with llama.cpp: "}
            <Link href={href} {...opens} className="text-primary hover:underline">
                {found.name}
                {opens.target && <NewTabIcon />}
            </Link>
            {found.llama_cpp
                ? ", its GGUF variant"
                : ", its GGUF variant, once its machines have minibrain[llamacpp]"}
        </span>
    );
}

export function PoolRow({
    placement,
    value,
    onChange,
    newTab = false,
    suggestCpu = false,
}: {
    placement: Placement | undefined;
    value: string;
    onChange: (value: string) => void;
    newTab?: boolean;
    suggestCpu?: boolean;
}) {
    const target = resolvedPool(placement, value);
    const chosen = placement?.pools.find((pool) => pool.name === target);
    const needs = needsText(chosen);
    return (
        <FormRow id="deploy-pool" label="Pool" align="start">
            <PickSelect
                id="deploy-pool"
                compact
                value={placement ? value : null}
                placeholder="Checking pools…"
                disabled={!placement}
                options={placement ? options(placement) : []}
                onChange={onChange}
            />
            {target && (
                <span className="text-sm text-muted-foreground">
                    {"Runs on "}
                    <PoolLink name={target} newTab={newTab} />
                    {needs && ` · ${needs}`}
                    {placement?.pool && placement.pool !== target && (
                        <>
                            {" · moves from "}
                            <PoolLink name={placement.pool} newTab={newTab} />
                        </>
                    )}
                </span>
            )}
            {suggestCpu && chosen?.faster_on_cpu && (
                <FasterOnCpuLine found={chosen.faster_on_cpu} newTab={newTab} />
            )}
            {chosen?.refused && (
                <span className="text-sm text-muted-foreground">
                    {`${chosen.refused} It keeps serving here until it is undeployed or moved.`}
                </span>
            )}
        </FormRow>
    );
}

export function replicasText(count: number): string {
    return `${count} ${count === 1 ? "replica" : "replicas"}`;
}

function roomText(placement: Placement | undefined, target: string | null): string {
    const gpus = placement?.pools.find((pool) => pool.name === target)?.fit.gpus ?? 1;
    const each = gpus > 1 ? `per ${gpus} GPUs` : "per GPU";
    return `One ${each} on NVIDIA machines, else one per machine: `;
}

function replicaRoom(placement: Placement | undefined, target: string | null): number {
    return placement?.pools.find((pool) => pool.name === target)?.room ?? 1;
}

function staying(placement: Placement | undefined, target: string | null): boolean {
    return Boolean(placement?.pool && placement.pool === target);
}

export function startingReplicas(
    placement: Placement | undefined,
    target: string | null,
    current: number | undefined,
): number {
    return staying(placement, target) ? (current ?? 1) : 1;
}

export function askedReplicas(
    placement: Placement | undefined,
    target: string | null,
    picked: number | null,
    value: number,
): number | undefined {
    return picked ?? (staying(placement, target) ? undefined : value);
}

function replicaOptions(room: number, value: number): PickOption[] {
    return Array.from({ length: Math.max(room, value) }, (_, index) => ({
        value: String(index + 1),
        label: replicasText(index + 1),
        disabled: index + 1 > room,
    }));
}

export function ReplicasRow({
    placement,
    target,
    value,
    onChange,
    disabled = false,
    note,
    selectClassName,
    newTab = false,
    children,
}: {
    placement: Placement | undefined;
    target: string | null;
    value: number;
    onChange: (value: number) => void;
    disabled?: boolean;
    note?: ReactNode;
    selectClassName?: string;
    newTab?: boolean;
    children?: ReactNode;
}) {
    const room = replicaRoom(placement, target);
    return (
        <FormRow id="deploy-replicas" label="Replicas" align="start">
            <div className={selectClassName ?? "w-full"}>
                <PickSelect
                    id="deploy-replicas"
                    compact
                    value={placement && target ? String(value) : null}
                    placeholder="Pick a pool first"
                    disabled={disabled || !placement || !target || room <= 1}
                    options={replicaOptions(room, value)}
                    onChange={(next) => onChange(Number(next))}
                />
            </div>
            {children}
            {note ? (
                <span className="text-sm text-muted-foreground">{note}</span>
            ) : (
                target && (
                    <span className="text-sm text-muted-foreground">
                        {roomText(placement, target)}
                        <PoolLink name={target} newTab={newTab} />
                        {` has room for ${room}`}
                    </span>
                )
            )}
        </FormRow>
    );
}
