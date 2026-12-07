import {
    IconChevronDown,
    IconDots,
    IconDownload,
    IconFileText,
    IconGitCompare,
    IconHistory,
    IconPlayerPlay,
    IconRocket,
} from "@tabler/icons-react";
import { useParams, useRouter } from "@tanstack/react-router";
import {
    Breadcrumbs,
    Button,
    type Crumb,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuRadioGroup,
    DropdownMenuRadioItem,
    DropdownMenuTrigger,
    Link,
    Tip,
} from "obp-ui";
import { useState } from "react";
import type { ModelRow, VersionInfo } from "~/api/client";
import { useJobMetrics, useJobUsage } from "~/api/jobPageQueries";
import { isActiveJob, useJob, useVersions } from "~/api/queries";
import { DeleteMenuItem } from "~/components/DeleteMenuItem";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { PageHeader, PageHeaderSkeleton } from "~/components/PageHeader";
import { Page, PanelColumns, PanelSections, SkeletonPanel } from "~/components/Section";
import { SkeletonFacts, SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import {
    modelCardHref,
    modelCompareHref,
    modelPageHref,
    modelVersionHref,
    versionNumberOf,
    versionPlaygroundHref,
} from "~/lib/modelLinks";
import { relativeTime } from "~/lib/time";
import { methodLabel } from "~/lib/trainingMethods";
import { deleteReason } from "../list/model";
import { DeleteVersionsDialog } from "./deleteVersions";
import { ExportDialog } from "./exportDialog";
import { GeneralAbilitySection } from "./generalAbility";
import { isDeployed, modelCrumbs } from "./header";
import { DeployVersionDialog, liveBlock, versionLabel } from "./makeLive";
import { EvaluationSection } from "./versionEvaluation";
import { VersionFailure } from "./versionFailure";
import { PromptLayoutSection } from "./versionLayout";
import { TrainingSection } from "./versionRun";
import { type Peers, type Phase, peersOf, phaseOf } from "./versionState";
import { RunProgress, VersionStatus } from "./versionStatus";
import { SummarySection } from "./versionSummary";
import { ScoreValue, runJob } from "./versions";

function shown(versions: VersionInfo[]): VersionInfo[] {
    return versions
        .filter((item) => item.status !== "deleting")
        .sort((a, b) => b.number - a.number);
}

function compareTarget(
    row: ModelRow,
    versions: VersionInfo[],
    version: VersionInfo,
): number | null {
    const others = shown(versions).filter(
        (item) => item.number !== version.number && item.status === "ready",
    );
    const live = isDeployed(row) ? others.find((item) => item.current) : undefined;
    const older = others.find((item) => item.number < version.number);
    return (live ?? older ?? others[0])?.number ?? null;
}

function VersionMenu({
    row,
    versions,
    version,
}: { row: ModelRow; versions: VersionInfo[]; version: VersionInfo }) {
    const router = useRouter();
    const can = useCan();
    const [deleting, setDeleting] = useState<VersionInfo[] | null>(null);
    const [exporting, setExporting] = useState(false);
    const ready = version.status === "ready";
    const exportable = ready && version.kind !== "prompt";
    const other = compareTarget(row, versions, version);
    return (
        <>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button
                        variant="outline"
                        size="icon"
                        aria-label={`More actions for v${version.number}`}
                    >
                        <IconDots />
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-60">
                    <DropdownMenuItem
                        disabled={!ready}
                        onSelect={() =>
                            router.history.push(versionPlaygroundHref(row.key, version.number))
                        }
                    >
                        <IconPlayerPlay />
                        Try in Playground
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        disabled={other === null}
                        onSelect={() =>
                            other !== null &&
                            router.history.push(modelCompareHref(row.key, other, version.number))
                        }
                    >
                        <IconGitCompare />
                        Compare with…
                    </DropdownMenuItem>
                    <DropdownMenuItem
                        disabled={!exportable || !can.build}
                        className={exportable ? undefined : "items-start"}
                        onSelect={() => setExporting(true)}
                    >
                        <IconDownload className={exportable ? undefined : "mt-0.5"} />
                        <span className="flex flex-col">
                            <span>Export…</span>
                            {!exportable && (
                                <span className="text-sm whitespace-normal text-muted-foreground">
                                    {version.kind === "prompt"
                                        ? "A prompt-only version has no weights of its own."
                                        : "Only a ready version can be exported."}
                                </span>
                            )}
                        </span>
                    </DropdownMenuItem>
                    {can.build && (
                        <DeleteMenuItem
                            label={`Delete v${version.number}`}
                            blocked={deleteReason(version)}
                            onSelect={() => setDeleting([version])}
                        />
                    )}
                </DropdownMenuContent>
            </DropdownMenu>
            <DeleteVersionsDialog
                row={row}
                doomed={deleting}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDeleted={() => router.history.push(modelPageHref(row.key, "versions"))}
            />
            <ExportDialog
                row={row}
                version={version}
                open={exporting}
                onOpenChange={setExporting}
            />
        </>
    );
}

function VersionPicker({
    row,
    versions,
    version,
}: { row: ModelRow; versions: VersionInfo[]; version: VersionInfo }) {
    const router = useRouter();
    const live = isDeployed(row) ? row.current_version : null;
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline" aria-label={`Version v${version.number}, pick another`}>
                    <IconHistory aria-hidden="true" />
                    <span className="tabular-nums">{`v${version.number}`}</span>
                    <IconChevronDown aria-hidden="true" />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="max-h-96 w-64">
                <DropdownMenuRadioGroup
                    value={String(version.number)}
                    onValueChange={(value) =>
                        router.history.push(modelVersionHref(row.key, Number(value)))
                    }
                >
                    {shown(versions).map((item) => (
                        <DropdownMenuRadioItem key={item.number} value={String(item.number)}>
                            <span className="tabular-nums">{versionLabel(item)}</span>
                            <span className="ml-auto flex items-center gap-2 text-sm text-muted-foreground tabular-nums">
                                {item.number === live && <span className="text-success">Live</span>}
                                <ScoreValue version={item} />
                            </span>
                        </DropdownMenuRadioItem>
                    ))}
                </DropdownMenuRadioGroup>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function deployReason(
    row: ModelRow,
    version: VersionInfo,
    phase: Phase,
    peers: Peers,
    builder: boolean,
): string | null {
    if (!builder) {
        return "You need build access to deploy.";
    }
    if (peers.isLive && isDeployed(row)) {
        return `v${version.number} is already live.`;
    }
    if (phase === "queued" || phase === "training") {
        return `v${version.number} is still training; it can be deployed once it is scored.`;
    }
    if (phase === "paused") {
        return `v${version.number} is paused; resume it, and it can be deployed once it is scored.`;
    }
    if (phase === "scoring") {
        return `v${version.number} is still being scored; it can be deployed once it is scored.`;
    }
    if (phase === "failed") {
        return `v${version.number} failed, so there is nothing to deploy.`;
    }
    if (phase === "cancelled") {
        return `v${version.number} was cancelled before it finished, so there is nothing to deploy.`;
    }
    return liveBlock(row, version);
}

function DeployButton({
    row,
    versions,
    version,
    phase,
    peers,
}: { row: ModelRow; versions: VersionInfo[]; version: VersionInfo; phase: Phase; peers: Peers }) {
    const can = useCan();
    const [open, setOpen] = useState(false);
    const blocked = deployReason(row, version, phase, peers, can.build);
    if (peers.isLive && isDeployed(row)) {
        return null;
    }
    return (
        <>
            <Tip tip={blocked}>
                <Button disabled={Boolean(blocked)} onClick={() => setOpen(true)}>
                    <IconRocket />
                    {`Deploy v${version.number}`}
                </Button>
            </Tip>
            {!blocked && (
                <DeployVersionDialog
                    row={row}
                    versions={versions}
                    number={open ? version.number : null}
                    onOpenChange={setOpen}
                />
            )}
        </>
    );
}

function captionOf(version: VersionInfo): string {
    const kind =
        version.kind !== "prompt"
            ? `Trained · ${methodLabel(version.method)}`
            : version.number === 0
              ? "Baseline, prompt only"
              : "Prompt only";
    return `${kind} · created ${relativeTime(version.created_at)}`;
}

function VersionLoading({ crumbs }: { crumbs: Crumb[] }) {
    return (
        <>
            <PageHeaderSkeleton label="Loading the version" crumbs={crumbs} />
            <PanelSections>
                <PanelColumns>
                    <SkeletonPanel>
                        <SkeletonFacts rows={5} />
                    </SkeletonPanel>
                    <SkeletonPanel>
                        <SkeletonFacts rows={5} />
                    </SkeletonPanel>
                </PanelColumns>
                <SkeletonPanel flush>
                    <SkeletonRows rows={4} lines={2} columns={["fill", "w-20", "w-24"]} />
                </SkeletonPanel>
            </PanelSections>
        </>
    );
}

export function VersionView({ row, number }: { row: ModelRow; number: number | null }) {
    const versions = useVersions(row.key);
    const list = versions.data ?? [];
    const version = list.find((item) => item.number === number);
    const run = version ? runJob(version) : undefined;
    const runDetail = useJob(run?.id ?? null);
    const detail = runDetail.data;
    const trained = run?.kind === "train";
    const metrics = useJobMetrics(run?.id ?? 0, Boolean(detail && isActiveJob(detail)), trained);
    const usage = useJobUsage(
        run?.id ?? 0,
        detail?.status ?? "",
        trained && Boolean(detail && detail.attempt > 0),
    );
    const crumbs = modelCrumbs(row, [
        { label: "Versions", href: modelPageHref(row.key, "versions") },
    ]);
    if (!version) {
        return (
            <Page wide>
                {versions.isLoading ? (
                    <VersionLoading crumbs={crumbs} />
                ) : versions.error ? (
                    <>
                        <Breadcrumbs items={crumbs} />
                        <QueryError error={versions.error} retry={versions.refetch} />
                    </>
                ) : (
                    <>
                        <Breadcrumbs items={crumbs} />
                        <NotFoundState
                            title="Version not found"
                            primary={{
                                label: "Go to Versions",
                                href: modelPageHref(row.key, "versions"),
                            }}
                            secondary={{ label: `Go to ${row.name}`, href: modelPageHref(row.key) }}
                        >
                            {number !== null
                                ? `${row.name} has no v${number}. It may have been deleted.`
                                : `${row.name} has no version with that number.`}
                        </NotFoundState>
                    </>
                )}
            </Page>
        );
    }
    const phase = phaseOf(version);
    const peers = peersOf(row, list, version);
    const trainMetrics = trained ? metrics.data : undefined;
    const active = version.job && isActiveJob(version.job) ? version.job : undefined;
    return (
        <Page wide>
            <PageHeader
                title={`${row.name} v${version.number}`}
                crumbs={crumbs}
                badge={<VersionStatus row={row} version={version} />}
                caption={captionOf(version)}
                actions={
                    <>
                        <VersionPicker row={row} versions={list} version={version} />
                        <Button variant="outline" asChild>
                            <Link href={modelCardHref(row.key, version.number)}>
                                <IconFileText />
                                Model card
                            </Link>
                        </Button>
                        <DeployButton
                            row={row}
                            versions={list}
                            version={version}
                            phase={phase}
                            peers={peers}
                        />
                        <VersionMenu row={row} versions={list} version={version} />
                    </>
                }
            />
            <RunProgress version={version} />
            <VersionFailure slug={row.key} version={version} />
            <PanelSections>
                <SummarySection
                    row={row}
                    version={version}
                    versions={list}
                    phase={phase}
                    peers={peers}
                    job={active ?? run}
                    detail={detail}
                />
                <TrainingSection
                    slug={row.key}
                    versions={list}
                    version={version}
                    phase={phase}
                    peers={peers}
                    run={run}
                    detail={trained ? detail : undefined}
                    wait={detail?.status === "queued" ? detail.wait : null}
                    metrics={trainMetrics}
                    usage={trained ? usage.data : undefined}
                    metricsError={trained ? (metrics.error ?? usage.error) : null}
                    onRetry={metrics.refetch}
                />
                <EvaluationSection
                    slug={row.key}
                    version={version}
                    versions={list}
                    phase={phase}
                    peers={peers}
                />
                <GeneralAbilitySection slug={row.key} version={version} />
                <PromptLayoutSection slug={row.key} version={version} />
            </PanelSections>
        </Page>
    );
}

export function useVersionNumber(): number | null {
    const { number } = useParams({ strict: false }) as { number?: string };
    return versionNumberOf(number);
}
