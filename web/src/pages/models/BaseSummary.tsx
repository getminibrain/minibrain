import {
    Button,
    CodeBlock,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogHeader,
    DialogTitle,
    Link,
    StatusDot,
    cn,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import type { CatalogEntry, CatalogResponse, CatalogVariantInfo } from "~/api/client";
import { useCatalog } from "~/api/queries";
import { NewTabIcon, NewTabLinks, useNewTab } from "~/components/NewTab";
import { PoolLink } from "~/components/PoolLink";
import { StatusText, type Tone } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";
import type { SourcePlan } from "./BaseSource";
import { type BaseOption, gigabytes, trainableVariant } from "./baseOptions";
import { scheme } from "./formats";
import { runnable } from "./runsHere";

const LOW_SPACE = 5 * 1024 ** 3;

export type DiskNeed = { size: number; free: number | null; verb: string } | null;

export function diskNeed(
    option: BaseOption | null,
    plan: SourcePlan,
    free: number | null | undefined,
): DiskNeed {
    const room = free ?? null;
    if (option?.kind === "catalogue" && !plan.installedKey && plan.variant) {
        return { size: plan.variant.size_bytes, free: room, verb: "download" };
    }
    if (!option && plan.target.kind === "path" && plan.found?.ok && plan.found.size_bytes) {
        return { size: plan.found.size_bytes, free: room, verb: "import" };
    }
    return null;
}

export function diskBlocks(need: DiskNeed): boolean {
    return need !== null && need.free !== null && need.size > need.free;
}

export function InlineAction({
    onClick,
    children,
}: {
    onClick: () => void;
    children: ReactNode;
}) {
    return (
        <Button type="button" variant="link" className="h-auto p-0" onClick={onClick}>
            {children}
        </Button>
    );
}

export function ActionLine({
    tone,
    active = false,
    text,
    children,
}: {
    tone: Tone;
    active?: boolean;
    text: ReactNode;
    children?: ReactNode;
}) {
    return (
        <div className="flex min-w-0 items-start gap-3">
            <span className="flex h-lh shrink-0 items-center">
                <StatusDot tone={tone} active={active} />
            </span>
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-2">
                <span className="tabular-nums">{text}</span>
                {children && (
                    <span className="flex flex-wrap items-baseline gap-x-2">
                        <Dot className="hidden @[30rem]:inline" />
                        {children}
                    </span>
                )}
            </div>
        </div>
    );
}

export function Dot({ className }: { className?: string }) {
    return (
        <span aria-hidden="true" className={cn("text-muted-foreground", className)}>
            ·
        </span>
    );
}

export function DiskLine({ need }: { need: DiskNeed }) {
    if (!need || need.free === null) {
        return null;
    }
    if (need.size > need.free) {
        return (
            <ActionLine
                tone="destructive"
                text={`Not enough disk space, short by ${gigabytes(need.size - need.free)} GB. Free up space on the model files disk first.`}
            />
        );
    }
    const left = need.free - need.size;
    if (left >= LOW_SPACE) {
        return null;
    }
    return (
        <ActionLine
            tone="warning"
            text={`Low on disk space: only ${gigabytes(left)} GB left after this ${need.verb}`}
        />
    );
}

function installed(entry: CatalogEntry, variant: CatalogVariantInfo): boolean {
    return entry.added.some(
        (added) => added.variant_id === variant.id && added.availability.state === "available",
    );
}

export function ServeOnlyLine({
    entry,
    onVariant,
    onPickAnother,
}: {
    entry: CatalogEntry | null;
    onVariant: (variant: string) => void;
    onPickAnother: () => void;
}) {
    const full = entry ? trainableVariant(entry) : undefined;
    if (!full) {
        return (
            <ActionLine tone="warning" text="This model has no format that can be trained">
                <InlineAction onClick={onPickAnother}>Pick another</InlineAction>
            </ActionLine>
        );
    }
    const where =
        entry && installed(entry, full) ? "on this install" : `${bytes(full.size_bytes)} download`;
    return (
        <ActionLine tone="warning" text="Quantized formats can't be trained">
            <InlineAction onClick={() => onVariant(full.id)}>{`Use ${scheme(full)}`}</InlineAction>
            <span className="text-muted-foreground tabular-nums">{`(${where})`}</span>
        </ActionLine>
    );
}

function PoolFit({
    pool,
    entry,
    variant,
}: { pool: { name: string; label: string }; entry: CatalogEntry; variant: string }) {
    const catalog = useCatalog(pool.name);
    const found = catalog.data?.entries.find((item) => item.id === entry.id);
    const fit = found?.variants.find((item) => item.id === variant)?.fit.level;
    if (!fit) {
        return (
            <li className="text-muted-foreground">
                {"Checking pool "}
                <PoolLink name={pool.name} />
                {"…"}
            </li>
        );
    }
    const fits = runnable(fit);
    return (
        <li>
            <StatusText tone={fits ? "success" : "neutral"} className="whitespace-normal">
                <span>
                    {fits ? "Runs on " : "Too large for "}
                    <PoolLink name={pool.name} />
                    {fits ? ": train and serve it there." : " too."}
                </span>
            </StatusText>
        </li>
    );
}

function RunElsewhere({
    option,
    catalog,
    open,
    onOpenChange,
}: {
    option: BaseOption;
    catalog: CatalogResponse;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const { entry, variant } = option;
    const newTab = useNewTab();
    if (!entry || !variant) {
        return null;
    }
    const origin = window.location.origin;
    const others = catalog.pools.filter((pool) => pool.name !== catalog.pool);
    const commands = `minibrain worker --coordinator ${origin} --pool gpu`;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <DialogHeader>
                    <DialogTitle>{`Where to run ${option.name}`}</DialogTitle>
                    <DialogDescription>
                        You can add it now either way: the weights download to this install, and it
                        trains or serves once a machine that fits joins a pool.
                    </DialogDescription>
                </DialogHeader>
                <div className="flex min-w-0 flex-col gap-panel-gap">
                    <section className="flex min-w-0 flex-col gap-1.5">
                        <h3 className="font-medium">A compute pool that fits</h3>
                        {others.length > 0 ? (
                            <ul className="flex flex-col gap-1">
                                {others.map((pool) => (
                                    <PoolFit
                                        key={pool.name}
                                        pool={pool}
                                        entry={entry}
                                        variant={variant.id}
                                    />
                                ))}
                            </ul>
                        ) : (
                            <p className="text-muted-foreground">
                                No other compute pool has a machine online yet.
                            </p>
                        )}
                    </section>
                    <section className="flex min-w-0 flex-col gap-1.5">
                        <h3 className="font-medium">A GPU machine in a new pool</h3>
                        <p className="text-muted-foreground">
                            Install minibrain on it and run this. It waits until an admin approves
                            it under Infrastructure, Machines, then trains and serves what the pool
                            is given:
                        </p>
                        <CodeBlock code={commands} language="bash" copyLabel="Copy the command" />
                        <Link
                            href="/infrastructure/machines"
                            className="w-fit text-primary hover:underline"
                            {...newTab}
                        >
                            See machines and pools in Infrastructure
                            <NewTabIcon />
                        </Link>
                    </section>
                </div>
            </DialogContent>
        </Dialog>
    );
}

export function ComputeAdvice({
    option,
    catalog,
    onPickAnother,
}: {
    option: BaseOption;
    catalog: CatalogResponse;
    onPickAnother: () => void;
}) {
    const [open, setOpen] = useState(false);
    return (
        <>
            <ActionLine
                tone="warning"
                text={
                    <NewTabLinks quiet>
                        {"Too large for "}
                        <PoolLink name={catalog.pool} />
                    </NewTabLinks>
                }
            >
                <InlineAction onClick={() => setOpen(true)}>Where to run it</InlineAction>
                <Dot />
                <InlineAction onClick={onPickAnother}>Pick a smaller one</InlineAction>
            </ActionLine>
            <RunElsewhere option={option} catalog={catalog} open={open} onOpenChange={setOpen} />
        </>
    );
}
