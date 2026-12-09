import { IconFileText, IconHistory } from "@tabler/icons-react";
import { Button, Link, RowActions, Tip, Tooltip, TooltipContent, TooltipTrigger, cn } from "obp-ui";
import type { ModelRow, VersionInfo } from "~/api/client";
import { useVersions } from "~/api/queries";
import { PanelSection } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { points } from "~/lib/format";
import { evaluationHref, modelCardHref, modelDataHref, modelVersionHref } from "~/lib/modelLinks";
import { isDeployed } from "./header";
import { SAME, deltaOf, liveOf, readyToDeploy, versionLabel } from "./makeLive";
import { type Phase, phaseOf, unmeasured } from "./versionState";
import { ScoreValue } from "./versions";

const SHOWN = 5;

function deltaTone(delta: number): string {
    if (delta > SAME) {
        return "text-success";
    }
    return delta < -SAME ? "text-destructive" : "text-muted-foreground";
}

function VersionName({ row, version }: { row: ModelRow; version: VersionInfo }) {
    return (
        <Tip tip={version.note}>
            <Link
                href={modelVersionHref(row.key, version.number)}
                className="block min-w-0 truncate font-medium tabular-nums hover:underline"
            >
                {versionLabel(version)}
            </Link>
        </Tip>
    );
}

function Marker({ isLive, ready }: { isLive: boolean; ready: boolean }) {
    if (isLive) {
        return <span className="text-sm text-muted-foreground">Live</span>;
    }
    return ready ? (
        <span className="text-sm whitespace-nowrap text-success">Ready to deploy</span>
    ) : null;
}

const PHASE_WORDS: Record<Phase, string> = {
    queued: "Queued",
    training: "Training",
    paused: "Paused",
    scoring: "Scoring",
    ready: "Ready",
    failed: "Failed",
    cancelled: "Cancelled",
    deleting: "Deleting",
};

function CardLink({ row, version }: { row: ModelRow; version: VersionInfo }) {
    return (
        <RowActions>
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Model card of v${version.number}`}
                        className="text-muted-foreground hover:text-foreground"
                        asChild
                    >
                        <Link href={modelCardHref(row.key, version.number)}>
                            <IconFileText />
                        </Link>
                    </Button>
                </TooltipTrigger>
                <TooltipContent>Model card</TooltipContent>
            </Tooltip>
        </RowActions>
    );
}

function VersionLine({
    row,
    version,
    live,
}: {
    row: ModelRow;
    version: VersionInfo;
    live: VersionInfo | undefined;
}) {
    const isLive = live?.number === version.number;
    const delta = deltaOf(version, live);
    const phase = phaseOf(version);
    const settled = phase === "ready";
    return (
        <li
            className={cn(
                "group/row relative col-span-5 grid h-10 grid-cols-subgrid items-center pr-2 pl-4",
                isLive && "bg-primary/6",
            )}
        >
            <VersionName row={row} version={version} />
            {settled ? (
                <>
                    <span className="text-right tabular-nums">
                        <ScoreValue version={version} />
                    </span>
                    <Tip
                        tip={
                            delta !== null && live
                                ? `${points(delta)} pts vs live v${live.number}`
                                : null
                        }
                    >
                        <span
                            className={cn(
                                "text-right text-sm whitespace-nowrap tabular-nums",
                                delta !== null && deltaTone(delta),
                            )}
                        >
                            {delta !== null && points(delta)}
                        </span>
                    </Tip>
                    <span className="text-right">
                        <Marker isLive={isLive} ready={readyToDeploy(version, live)} />
                    </span>
                </>
            ) : (
                <span className="col-span-3 min-w-0 truncate text-sm text-muted-foreground">
                    {PHASE_WORDS[phase]}
                </span>
            )}
            {version.status === "deleting" ? <span /> : <CardLink row={row} version={version} />}
        </li>
    );
}

function MeasureHint({ row }: { row: ModelRow }) {
    return (
        <li className="col-span-5 flex min-h-10 items-center px-4 py-2 text-sm text-muted-foreground">
            <span>
                {"Nothing measures v0 yet. "}
                <Link
                    href={evaluationHref(row.key, "test-examples")}
                    className="text-primary hover:underline"
                >
                    Add test examples
                </Link>
                {" or "}
                <Link href={modelDataHref(row.key)} className="text-primary hover:underline">
                    pick a dataset
                </Link>
                {" to score it."}
            </span>
        </li>
    );
}

function recent(versions: VersionInfo[], live: VersionInfo | undefined): VersionInfo[] {
    const newest = [...versions].sort((a, b) => b.number - a.number);
    const top = newest.slice(0, SHOWN);
    if (!live || top.some((version) => version.number === live.number)) {
        return top;
    }
    return [...top.slice(0, SHOWN - 1), live];
}

export function VersionsPanel({ row, versions }: { row: ModelRow; versions: VersionInfo[] }) {
    const loading = useVersions(row.key).isLoading;
    const can = useCan();
    const live = isDeployed(row) ? liveOf(versions) : undefined;
    const shown = recent(versions, live);
    const zero = versions.length === 1 ? versions[0] : undefined;
    const hint = can.build && zero !== undefined && zero.number === 0 && unmeasured(zero);
    return (
        <PanelSection icon={IconHistory} title="Versions" flush>
            <ol className="grid h-51 auto-rows-min grid-cols-[minmax(0,auto)_1fr_auto_auto_auto] gap-x-2 divide-y">
                {loading ? (
                    <li className="col-span-5">
                        <SkeletonRows
                            label="Loading versions"
                            rows={4}
                            columns={["fill", "w-12", "w-24"]}
                            rowClassName="h-10 px-4"
                        />
                    </li>
                ) : shown.length === 0 ? (
                    <li className="col-span-5 flex h-10 items-center px-4 text-muted-foreground">
                        No versions yet.
                    </li>
                ) : (
                    shown.map((version) => (
                        <VersionLine key={version.number} row={row} version={version} live={live} />
                    ))
                )}
                {!loading && hint && <MeasureHint row={row} />}
            </ol>
        </PanelSection>
    );
}
