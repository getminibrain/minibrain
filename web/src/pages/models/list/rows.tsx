import { IconEye, IconPlayerPlay, IconRocket, IconRocketOff } from "@tabler/icons-react";
import {
    Busy,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    Link,
    Skeleton,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import { SkeletonBar } from "~/components/Skeletons";
import { When } from "~/components/When";
import { DataSentMark } from "~/components/models/DataSent";
import { Requests } from "~/components/models/ModelMetrics";
import { plural } from "~/lib/format";
import { modelPageHref, modelVersionHref, playgroundHref } from "~/lib/modelLinks";
import { bytes } from "~/lib/time";
import {
    CostCell,
    DataCell,
    LiveStatus,
    ModelAvatar,
    Muted,
    ScoreBadge,
    ScoreFacts,
    ScoreGain,
    StatusLineText,
    VersionName,
    VersionStatus,
} from "./cells";
import { COLUMNS, type Column } from "./filters";
import {
    type ListModel,
    type StatusHint,
    baselineOf,
    bestOf,
    childCount,
    costOf,
    costShown,
    deployed,
    headlineOf,
    hrefOf,
    isDeployed,
    liveOf,
    pct,
    replicasOf,
    settled,
    statusLines,
    usageOf,
    variantLine,
} from "./model";
import { ActionsCell, MenuTrigger, ModelActions, VersionMenu } from "./rowMenus";
import {
    Cells,
    Chevron,
    ChildBox,
    type Handlers,
    LiveDot,
    Milliseconds,
    ROW_GRID,
    ROW_STATE,
    type RowProps,
    rowEvents,
} from "./rowParts";

function QualityCell({ model, on }: { model: ListModel; on: Handlers }) {
    const headline = headlineOf(model);
    if (model.kind === "base" || !headline || headline.score == null) {
        return <Muted>{settled(model) ? "Not scored" : "—"}</Muted>;
    }
    const live = liveOf(model);
    const baseline = baselineOf(model);
    const best = bestOf(model);
    const better =
        best && best.number !== headline.number && (best.score ?? 0) > headline.score
            ? best
            : undefined;
    const showBaseline = baseline && baseline.number !== headline.number ? baseline : undefined;
    const facts: [string, number | null | undefined][] = [
        [live ? `Live v${headline.number}` : `v${headline.number}, not live`, headline.score],
        ...(better ? ([[`Best v${better.number}`, better.score]] as [string, number][]) : []),
        ...(showBaseline
            ? ([[`Baseline v${showBaseline.number}, prompt only`, showBaseline.score]] as [
                  string,
                  number,
              ][])
            : []),
    ];
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <button
                    type="button"
                    aria-label={`Quick look at ${model.name}, held-out score ${pct(headline.score)}`}
                    onClick={() => on.peek(model)}
                    className="relative z-10 -mx-1.5 flex items-baseline gap-2 rounded-md px-1.5 py-1 text-left whitespace-nowrap hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                >
                    <span
                        className={cn(
                            "font-semibold tabular-nums",
                            !live && "text-muted-foreground",
                        )}
                    >
                        {pct(headline.score)}
                    </span>
                    {showBaseline?.score != null && (
                        <ScoreGain value={headline.score - showBaseline.score} versus="baseline" />
                    )}
                </button>
            </TooltipTrigger>
            <TooltipContent>
                <ScoreFacts rows={facts} />
            </TooltipContent>
        </Tooltip>
    );
}

function StatusHintLink({ hint }: { hint: StatusHint }) {
    return (
        <>
            <span aria-hidden="true" className="text-faint">
                ·
            </span>
            <Link
                href={hint.href}
                className="relative z-10 rounded-sm text-sm text-muted-foreground hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
                {hint.text}
            </Link>
        </>
    );
}

function ModelStatus({ model }: { model: ListModel }) {
    const lines = statusLines(model);
    const [first] = lines;
    const prefix =
        model.kind === "base" && model.variants.length > 1 && first.kind !== "update"
            ? first.row.variant_label
            : null;
    return (
        <span className="flex min-w-0 flex-col items-start gap-y-0.5">
            {lines.map((line, index) => (
                <span
                    key={line.kind}
                    className="flex min-w-0 max-w-full flex-wrap items-center gap-x-2 gap-y-0.5"
                >
                    {index === 0 && prefix && line.kind !== "on" && line.kind !== "off" && (
                        <span className="text-sm text-muted-foreground">{prefix}</span>
                    )}
                    <StatusLineText line={line} replicas={replicasOf(model)} />
                    {line.hint && <StatusHintLink hint={line.hint} />}
                </span>
            ))}
        </span>
    );
}

function baseFacts(model: ListModel): string {
    if (model.variants.length === 1) {
        const row = model.row;
        const size = row.size_bytes ? bytes(row.size_bytes) : null;
        return (
            [row.variant_label, size, row.serve_only ? "Serve-only" : null]
                .filter(Boolean)
                .join(" · ") || "Base model"
        );
    }
    const live = model.variants.filter(isDeployed).length;
    return `${plural(model.variants.length, "variant")} · ${live} deployed`;
}

const SKELETON_NAMES = ["w-40", "w-28", "w-48", "w-32", "w-36", "w-24", "w-44"];
const SKELETON_FACTS = ["w-24", "w-32", "w-20", "w-28", "w-24", "w-36", "w-20"];

export function SkeletonModelRows({ columns, nested }: { columns: Column[]; nested: boolean }) {
    return (
        <Busy label="Loading models" className="col-span-full grid grid-cols-subgrid">
            <div className="col-span-full -mt-px flex h-8 items-center gap-1.5 border-y px-4">
                <SkeletonBar small className="w-20" />
            </div>
            <ul className="col-span-full grid grid-cols-subgrid divide-y">
                {SKELETON_NAMES.map((name, index) => (
                    <li key={name + SKELETON_FACTS[index]} className={cn(ROW_GRID, "py-3")}>
                        <div className="flex min-w-0 items-center gap-2">
                            {nested && <span className="size-6 shrink-0" />}
                            <Skeleton className="size-8 shrink-0 rounded-lg" />
                            <div className="ml-1 flex min-w-0 flex-col">
                                <SkeletonBar className={name} />
                                <SkeletonBar small className={SKELETON_FACTS[index]} />
                            </div>
                        </div>
                        {COLUMNS.filter((column) => columns.includes(column.id)).map((column) => (
                            <SkeletonBar key={column.id} className="w-12" />
                        ))}
                        <div className="flex items-center gap-2">
                            <Skeleton className="size-3 shrink-0 rounded-full" />
                            <SkeletonBar className="w-16" />
                        </div>
                        <span className="size-8" />
                    </li>
                ))}
            </ul>
        </Busy>
    );
}

export function ModelLine({
    model,
    expanded,
    onToggle,
    on,
    ...props
}: RowProps & {
    model: ListModel;
    expanded: boolean;
    onToggle: () => void;
    on: Handlers;
}) {
    const children = props.nested ? childCount(model) : 0;
    const usage = usageOf(model);
    const live = deployed(model);
    const cost = costOf(model);
    const deleting =
        model.row.teardown?.kind === "delete" && model.row.teardown.state === "running";
    return (
        <li
            {...rowEvents(props, false)}
            aria-expanded={children > 0 ? expanded : undefined}
            aria-label={model.name}
            className={cn(ROW_GRID, ROW_STATE, "gap-y-1 py-3", deleting && "opacity-60")}
        >
            <div data-column="model" className="flex min-w-0 items-center gap-2 self-stretch">
                {props.nested && (
                    <Chevron
                        name={model.name}
                        expandable={children > 0}
                        expanded={expanded}
                        noun={model.kind === "base" ? "variants" : "versions"}
                        onToggle={onToggle}
                    />
                )}
                <ModelAvatar model={model} />
                <div className="ml-1 flex min-w-0 flex-col">
                    <Link
                        href={hrefOf(model)}
                        tabIndex={-1}
                        className="truncate font-semibold text-foreground"
                    >
                        {model.name}
                    </Link>
                    <span className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground tabular-nums">
                        <span
                            className={cn(
                                "truncate",
                                (model.row.data_sent?.length ?? 0) > 0 && "shrink-0",
                            )}
                        >
                            {model.kind === "custom" ? `On ${model.baseName}` : baseFacts(model)}
                        </span>
                        {model.kind === "custom" && (
                            <DataSentMark
                                sent={model.row.data_sent ?? []}
                                className="relative z-10 min-w-0 shrink"
                            />
                        )}
                    </span>
                </div>
            </div>
            <Cells
                columns={props.columns}
                cells={{
                    data:
                        model.kind === "custom" ? (
                            <DataCell dataset={model.row.dataset} />
                        ) : (
                            <Muted />
                        ),
                    quality: <QualityCell model={model} on={on} />,
                    requests: (
                        <div className="relative z-10">
                            <Requests usage={usage} live={live} />
                        </div>
                    ),
                    cost: <CostCell shown={costShown(usage, cost)} />,
                    p95: <Milliseconds value={usage?.p95_ms} />,
                }}
            />
            <div data-column="status" className="min-w-0">
                <ModelStatus model={model} />
            </div>
            <ModelActions model={model} on={on} can={props.can} />
        </li>
    );
}

export function VersionLine({
    model,
    version,
    on,
    ...props
}: RowProps & { model: ListModel; version: ModelVersionRow; on: Handlers }) {
    const replicas = replicasOf(model);
    return (
        <li
            {...rowEvents(props, true)}
            aria-label={`${model.name} v${version.number}`}
            className={cn(
                ROW_GRID,
                ROW_STATE,
                "py-1.5",
                version.status === "deleting" && "opacity-60",
            )}
        >
            <div data-column="model" className="flex min-w-0 items-center gap-2 self-stretch">
                <ChildBox
                    label={`Select ${model.name} v${version.number}`}
                    selected={props.selected}
                    selectable={props.selectable}
                    onSelect={props.onSelect}
                />
                <span className="ml-1 flex min-w-0 items-center gap-2">
                    <LiveDot row={model.row} live={version.live} />
                    <Link
                        href={modelVersionHref(model.key, version.number)}
                        tabIndex={-1}
                        className="shrink-0 whitespace-nowrap font-medium text-foreground tabular-nums"
                    >
                        <VersionName version={version} />
                    </Link>
                    <When
                        value={version.created_at}
                        className="min-w-0 truncate text-sm text-muted-foreground"
                    />
                </span>
            </div>
            <Cells
                columns={props.columns}
                cells={{
                    data:
                        version.dataset_version != null ? (
                            <span className="text-muted-foreground tabular-nums">{`v${version.dataset_version}`}</span>
                        ) : null,
                    quality:
                        version.score == null ? (
                            <Muted />
                        ) : (
                            <span className="flex items-center gap-2 tabular-nums">
                                <span className={cn(!version.live && "text-muted-foreground")}>
                                    {pct(version.score)}
                                </span>
                                <ScoreBadge model={model} version={version} />
                            </span>
                        ),
                    requests: version.usage ? (
                        <div className="relative z-10">
                            <Requests usage={version.usage} live={version.live} />
                        </div>
                    ) : null,
                    cost: costShown(version.usage, version.cost) ? (
                        <CostCell shown={costShown(version.usage, version.cost)} />
                    ) : null,
                    p95: version.usage ? <Milliseconds value={version.usage.p95_ms} /> : null,
                }}
            />
            <div data-column="status" className="min-w-0">
                <VersionStatus row={model.row} version={version} replicas={replicas} />
            </div>
            <ActionsCell
                pad="-my-1.5 py-1.5"
                menu={<VersionMenu model={model} version={version} on={on} can={props.can} />}
            />
        </li>
    );
}

function VariantStatus({ row }: { row: ModelRow }) {
    const line = variantLine(row);
    return (
        <span className="flex min-w-0 flex-col items-start">
            {line.kind === "on" ? (
                <LiveStatus replicas={row.replicas ?? []} pool={row.deployment.pool} />
            ) : (
                <StatusLineText line={line} replicas={row.replicas ?? []} />
            )}
            {row.update_available && (
                <Tooltip>
                    <TooltipTrigger asChild>
                        <button
                            type="button"
                            className="relative z-10 rounded-sm text-left text-sm text-info"
                        >
                            Update available
                        </button>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-xs whitespace-normal">
                        A newer revision of these weights is in the catalogue. Discover downloads
                        it.
                    </TooltipContent>
                </Tooltip>
            )}
        </span>
    );
}

export function VariantLine({
    model,
    row,
    on,
    ...props
}: RowProps & { model: ListModel; row: ModelRow; on: Handlers }) {
    const label = row.variant_label ?? row.name;
    const live = isDeployed(row);
    const ready = row.availability.state === "available" && !row.health && !row.teardown;
    return (
        <li
            {...rowEvents(props, true)}
            aria-label={`${model.name} ${label}`}
            className={cn(ROW_GRID, ROW_STATE, "py-1.5")}
        >
            <div data-column="model" className="flex min-w-0 items-center gap-2 self-stretch">
                <ChildBox
                    label={`Select ${model.name} ${label}`}
                    selected={props.selected}
                    selectable={props.selectable}
                    onSelect={props.onSelect}
                />
                <span className="ml-1 flex min-w-0 items-center gap-2">
                    <LiveDot row={row} live={live} />
                    <span className="flex min-w-0 flex-col">
                        <span className="flex items-baseline gap-2 whitespace-nowrap">
                            <span className="font-medium">{label}</span>
                            <span className="text-sm text-muted-foreground tabular-nums">
                                {[
                                    row.size_bytes ? bytes(row.size_bytes) : null,
                                    row.serve_only ? "Serve-only" : "Trainable",
                                ]
                                    .filter(Boolean)
                                    .join(" · ")}
                            </span>
                        </span>
                        <span className="truncate font-mono text-sm text-muted-foreground">
                            {row.key}
                        </span>
                    </span>
                </span>
            </div>
            <Cells
                columns={props.columns}
                cells={{
                    requests: row.usage ? (
                        <div className="relative z-10">
                            <Requests usage={row.usage} live={live} />
                        </div>
                    ) : null,
                    cost: row.usage ? <CostCell shown={costShown(row.usage, null)} /> : null,
                    p95: row.usage ? <Milliseconds value={row.usage.p95_ms} /> : null,
                }}
            />
            <div data-column="status" className="min-w-0">
                <VariantStatus row={row} />
            </div>
            <ActionsCell
                pad="-my-1.5 py-1.5"
                menu={
                    <DropdownMenu>
                        <MenuTrigger label={`More actions for ${model.name} ${label}`} />
                        <DropdownMenuContent align="end" className="w-64">
                            <DropdownMenuItem onSelect={() => on.open(modelPageHref(row.key))}>
                                <IconEye />
                                {`Open ${label}`}
                            </DropdownMenuItem>
                            {row.availability.state === "available" && (
                                <DropdownMenuItem onSelect={() => on.open(playgroundHref(row.key))}>
                                    <IconPlayerPlay />
                                    {`Try ${label}`}
                                </DropdownMenuItem>
                            )}
                            {props.can.build && !live && ready && (
                                <DropdownMenuItem onSelect={() => on.deploy([row])}>
                                    <IconRocket />
                                    Deploy
                                </DropdownMenuItem>
                            )}
                            {props.can.build && live && (
                                <DropdownMenuItem onSelect={() => on.undeploy([row])}>
                                    <IconRocketOff />
                                    Undeploy
                                </DropdownMenuItem>
                            )}
                            {props.can.admin && (
                                <DeleteMenuItem
                                    label="Delete files"
                                    onSelect={() =>
                                        on.remove([
                                            {
                                                key: `base:${row.key}`,
                                                model: row,
                                                version: null,
                                            },
                                        ])
                                    }
                                />
                            )}
                        </DropdownMenuContent>
                    </DropdownMenu>
                }
            />
        </li>
    );
}

export function MoreLine({
    model,
    shown,
    searching,
}: {
    model: ListModel;
    shown: number;
    searching: boolean;
}) {
    const total = model.versions.length;
    return (
        <li className="col-span-full flex items-center gap-3 py-1.5 pr-4 pl-[5.75rem] text-sm">
            <span className="text-muted-foreground tabular-nums">
                {searching
                    ? `${shown} of ${plural(total, "version")} match`
                    : `Showing ${shown} of ${total}`}
            </span>
            <Link
                href={modelPageHref(model.key, "versions")}
                className="text-primary hover:underline"
            >
                {`All ${total} versions →`}
            </Link>
        </li>
    );
}
