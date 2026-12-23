import { Link, type PickOption, PickSelect } from "obp-ui";
import type { ReactNode } from "react";
import type { GgufSuggestion, Placement, PoolPlacement } from "~/api/client";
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
    const share = expertsInRam(pool) ? "experts partly in RAM" : shareText(pool);
    if (share === null) {
        return `Needs ${bytes(pool.fit.needed_bytes)}`;
    }
    return pool.fit.level === "limited" ? `Tight · ${share}` : `Runs · ${share}`;
}

function expertsInRam(pool: PoolPlacement): boolean {
    return Boolean(pool.fit.experts_in_ram);
}

function inRamText(pool: PoolPlacement): string {
    const { experts_in_ram, expert_layers } = pool.fit;
    return `, the experts of ${experts_in_ram} of ${expert_layers} layers in RAM`;
}

function needsText(pool: PoolPlacement | undefined): string | null {
    if (!pool) {
        return null;
    }
    if (pool.machines === 0) {
        return "Waits for a machine to come online";
    }
    const share = shareText(pool);
    const needs = share ? `Needs ${share}` : `Needs ${bytes(pool.fit.needed_bytes)}`;
    return expertsInRam(pool) ? `${needs}${inRamText(pool)}` : needs;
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

function ggufTail(found: GgufSuggestion): string {
    const where = found.experts_in_ram
        ? ", its GGUF variant, experts partly in RAM"
        : ", its GGUF variant";
    return found.llama_cpp ? where : `${where}, once its machines have minibrain[llamacpp]`;
}

function suggestedPool(
    placement: Placement | undefined,
    target: string | null,
): PoolPlacement | undefined {
    const pools = placement?.pools ?? [];
    return target
        ? pools.find((pool) => pool.name === target)
        : pools.find((pool) => pool.gguf_variant);
}

function GgufLine({ pool, newTab }: { pool: PoolPlacement; newTab: boolean }) {
    const opens = useNewTab(newTab);
    const found = pool.gguf_variant;
    if (!found) {
        return null;
    }
    const href = found.installed ? modelPageHref(found.key) : discoverModelHref(found.catalog_id);
    return (
        <span className="text-sm text-muted-foreground">
            {found.reason === "cpu" ? (
                "Runs faster on a CPU with llama.cpp: "
            ) : (
                <>
                    {"Fits the GPUs of "}
                    <PoolLink name={pool.name} newTab={newTab} />
                    {" with llama.cpp: "}
                </>
            )}
            <Link href={href} {...opens} className="text-primary hover:underline">
                {found.name}
                {opens.target && <NewTabIcon />}
            </Link>
            {ggufTail(found)}
        </span>
    );
}

export function PoolRow({
    placement,
    value,
    onChange,
    newTab = false,
    suggestGguf = false,
}: {
    placement: Placement | undefined;
    value: string;
    onChange: (value: string) => void;
    newTab?: boolean;
    suggestGguf?: boolean;
}) {
    const target = resolvedPool(placement, value);
    const chosen = placement?.pools.find((pool) => pool.name === target);
    const needs = needsText(chosen);
    const suggested = suggestedPool(placement, target);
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
            {target && needs && (
                <span className="text-sm text-muted-foreground">
                    {needs}
                    {placement?.pool && placement.pool !== target && (
                        <>
                            {" · moves from "}
                            <PoolLink name={placement.pool} newTab={newTab} />
                        </>
                    )}
                </span>
            )}
            {suggestGguf && suggested && <GgufLine pool={suggested} newTab={newTab} />}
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
    return `One ${each} on NVIDIA machines, else one per machine`;
}

export function RoomNote({
    placement,
    target,
}: {
    placement: Placement | undefined;
    target: string;
}) {
    return (
        <>
            {`${roomText(placement, target)}: `}
            <PoolLink name={target} />
            {` has room for ${replicaRoom(placement, target)}`}
        </>
    );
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
    children,
}: {
    placement: Placement | undefined;
    target: string | null;
    value: number;
    onChange: (value: number) => void;
    disabled?: boolean;
    note?: ReactNode;
    selectClassName?: string;
    children?: ReactNode;
}) {
    const room = replicaRoom(placement, target);
    return (
        <FormRow
            id="deploy-replicas"
            label="Replicas"
            align="start"
            tip={target && !note ? `${roomText(placement, target)}.` : undefined}
        >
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
                    <span className="text-sm text-muted-foreground">{`Room for ${room}`}</span>
                )
            )}
        </FormRow>
    );
}
