import { IconGitCompare, IconHistory, IconTrash, IconX } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    DataGrid,
    Link,
    Tip,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { useMemo, useState } from "react";
import type { JobInfo, ModelRow, VersionInfo } from "~/api/client";
import { PanelSection, PanelSections } from "~/components/Section";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { percent, points } from "~/lib/format";
import { durationText, jobSeconds } from "~/lib/jobs";
import { metricName } from "~/lib/metrics";
import { modelCompareHref, modelVersionHref, trainingMethodOf } from "~/lib/modelLinks";
import { methodShort } from "~/lib/trainingMethods";
import { deleteReason } from "../list/model";
import { DeleteVersionsDialog } from "./deleteVersions";
import { isDeployed } from "./header";
import { DeployVersionDialog, isBaseline, liveOf, ruleReason, versionLabel } from "./makeLive";
import { labelOf, startFrom } from "./train/recipe";
import { VersionActions } from "./versionActions";
import { RunStatus, newestFirst, versionStatusRank } from "./versionStatus";

const PRESET_SETTINGS = new Set(["rank", "epochs", "learning_rate", "max_rows", "seed"]);

function presetOf(version: VersionInfo): string {
    const recipe = version.recipe as Record<string, unknown>;
    const overrides = Array.isArray(recipe.overrides) ? (recipe.overrides as string[]) : [];
    if (overrides.length === 0) {
        return "Default";
    }
    const start = startFrom(recipe, trainingMethodOf(version.method) ?? "sft");
    if (start.custom || overrides.some((name) => !PRESET_SETTINGS.has(name))) {
        return "Custom";
    }
    return labelOf(start.basis);
}

function trainingText(version: VersionInfo): string {
    if (version.kind === "prompt") {
        return "Instructions";
    }
    const preset = presetOf(version);
    return version.method && version.method !== "sft"
        ? `${methodShort(version.method)} · ${preset}`
        : preset;
}

export function recipeText(version: VersionInfo): string {
    const data =
        version.dataset_version_number !== null && version.dataset_version_number !== undefined
            ? `data v${version.dataset_version_number}`
            : "no data";
    if (version.kind === "prompt") {
        return `Instructions only · ${data}`;
    }
    const recipe = version.recipe as { strategy?: string; rank?: number };
    const adapter = recipe.strategy === "qlora" ? "QLoRA" : "LoRA";
    return `SFT · ${adapter}${recipe.rank ? ` r${recipe.rank}` : ""} · ${data}`;
}

export function ScoreValue({ version }: { version: VersionInfo }) {
    if (version.score !== null) {
        return <>{percent(version.score)}</>;
    }
    return version.status === "ready" ? (
        <span className="text-muted-foreground">Not scored</span>
    ) : (
        <>–</>
    );
}

export function runJob(version: VersionInfo): JobInfo | undefined {
    return version.run ?? version.job ?? undefined;
}

function ScoreBadge({
    row,
    version,
    versions,
}: { row: ModelRow; version: VersionInfo; versions: VersionInfo[] }) {
    if (isBaseline(version) || version.status !== "ready" || version.score === null) {
        return null;
    }
    const live = isDeployed(row) ? liveOf(versions) : undefined;
    if (live?.number === version.number) {
        return null;
    }
    if (version.promotion && !version.promotion.passed && !version.live_at) {
        return (
            <Tooltip>
                <TooltipTrigger asChild>
                    <Badge variant="neutral" tabIndex={0}>
                        misses deploy rule
                    </Badge>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs whitespace-normal">
                    {ruleReason(version)}
                </TooltipContent>
            </Tooltip>
        );
    }
    if (live && live.score !== null && version.score > live.score) {
        return <Badge variant="success">{`${points(version.score - live.score)} vs live`}</Badge>;
    }
    return null;
}

function durationOf(job: JobInfo | undefined): string {
    const seconds = job ? jobSeconds(job) : -1;
    return seconds < 0 ? "–" : durationText(seconds);
}

function versionColumns(
    row: ModelRow,
    versions: VersionInfo[],
    metric: string,
): ColumnDef<VersionInfo, unknown>[] {
    return [
        {
            id: "version",
            header: "Version",
            meta: {
                description:
                    "The version's number, v0 being the untrained baseline; hover it for its note.",
            },
            accessorFn: (version) => version.number,
            enableHiding: false,
            cell: ({ row: { original: version } }) => (
                <span className="whitespace-nowrap">
                    <Tip tip={version.note}>
                        <Link
                            href={modelVersionHref(row.key, version.number)}
                            className="relative z-10 font-medium tabular-nums hover:underline"
                        >
                            {versionLabel(version)}
                        </Link>
                    </Tip>
                    {isBaseline(version) && (
                        <span className="ml-2 text-sm text-muted-foreground">untrained</span>
                    )}
                </span>
            ),
        },
        {
            id: "status",
            header: "Status",
            meta: {
                description:
                    "Deployed, ready, queued, training, scoring or failed, with progress while a job runs.",
            },
            accessorFn: (version) => versionStatusRank(row, version),
            cell: ({ row: { original: version } }) => <RunStatus row={row} version={version} />,
        },
        {
            id: "score",
            header: metric,
            meta: {
                description:
                    "The version's main metric on its held-out rows and test examples, with its gain over live or a missed rule.",
            },
            accessorFn: (version) => version.score ?? -1,
            cell: ({ row: { original: version } }) => (
                <span className="inline-flex items-center gap-2 tabular-nums">
                    <ScoreValue version={version} />
                    <ScoreBadge row={row} version={version} versions={versions} />
                </span>
            ),
        },
        {
            id: "note",
            header: "Note",
            meta: { description: "The note written on the version, such as what changed in it." },
            accessorFn: (version) => version.note ?? "",
            cell: ({ row: { original: version } }) =>
                version.note ? (
                    <span className="block max-w-64 truncate text-muted-foreground">
                        {version.note}
                    </span>
                ) : (
                    <span className="text-muted-foreground">–</span>
                ),
        },
        {
            id: "data",
            header: "Data",
            meta: { description: "The dataset version the version was made from." },
            accessorFn: (version) => version.dataset_version_number ?? -1,
            cell: ({ row: { original: version } }) => {
                const data = version.dataset_version_number;
                return data === null || data === undefined ? (
                    <span className="text-muted-foreground">–</span>
                ) : (
                    <span className="tabular-nums">{`v${data}`}</span>
                );
            },
        },
        {
            id: "training",
            header: "Training",
            meta: {
                description:
                    "Instructions for a prompt-only version, else the method and recipe its run used.",
            },
            accessorFn: trainingText,
            cell: ({ row: { original: version } }) => (
                <span className="whitespace-nowrap">{trainingText(version)}</span>
            ),
        },
        {
            id: "started",
            header: "Started",
            meta: {
                description:
                    "When the run that made the version started, or when the version was made.",
            },
            accessorFn: (version) => Date.parse(runJob(version)?.started_at ?? version.created_at),
            cell: ({ row: { original: version } }) => (
                <span className="text-muted-foreground">
                    <When value={runJob(version)?.started_at ?? version.created_at} />
                </span>
            ),
        },
        {
            id: "duration",
            header: "Duration",
            meta: {
                description: "How long the run that made the version took, or has taken so far.",
            },
            accessorFn: (version) => {
                const job = runJob(version);
                return job ? jobSeconds(job) : -1;
            },
            cell: ({ row: { original: version } }) => (
                <span className="whitespace-nowrap tabular-nums">
                    {durationOf(runJob(version))}
                </span>
            ),
        },
    ];
}

function VersionsTable({ row, versions }: { row: ModelRow; versions: VersionInfo[] }) {
    const router = useRouter();
    const can = useCan();
    const [picked, setPicked] = useState<number[]>([]);
    const [promoting, setPromoting] = useState<number | null>(null);
    const [deleting, setDeleting] = useState<{ doomed: VersionInfo[]; note?: string } | null>(null);
    const ordered = newestFirst(versions);
    const chosen = versions.filter((version) => picked.includes(version.number));
    const sorted = chosen
        .filter((version) => version.score !== null)
        .map((version) => version.number)
        .sort((a, b) => a - b);
    const deletable = chosen.filter((version) => deleteReason(version) === null);
    const metric = metricName(versions.find((version) => version.main_metric)?.main_metric);
    const columns = useMemo(() => versionColumns(row, versions, metric), [row, versions, metric]);
    const kept = chosen
        .filter((version) => !deletable.includes(version))
        .map((version) =>
            version.status === "deleting"
                ? `v${version.number} is already being deleted.`
                : `v${version.number} stays: it is the baseline every version is scored against.`,
        );
    const keptNote = kept.length > 0 ? kept.join(" ") : undefined;
    return (
        <PanelSection
            icon={IconHistory}
            title="Versions"
            actions={
                picked.length > 0 && (
                    <>
                        <Button variant="outline" onClick={() => setPicked([])}>
                            <IconX aria-hidden="true" />
                            Clear
                        </Button>
                        <Tip
                            tip={
                                sorted.length === 2
                                    ? null
                                    : "Tick two scored versions to compare them."
                            }
                        >
                            <Button
                                variant="outline"
                                disabled={sorted.length !== 2}
                                onClick={() =>
                                    router.history.push(
                                        modelCompareHref(row.key, sorted[0], sorted[1]),
                                    )
                                }
                            >
                                <IconGitCompare aria-hidden="true" />
                                {sorted.length === 2
                                    ? `Compare v${sorted[0]} and v${sorted[1]}`
                                    : "Compare"}
                            </Button>
                        </Tip>
                        {can.build && (
                            <Tip tip={deletable.length === 0 ? (keptNote ?? null) : null}>
                                <Button
                                    variant="destructive"
                                    disabled={deletable.length === 0}
                                    onClick={() =>
                                        setDeleting({ doomed: deletable, note: keptNote })
                                    }
                                >
                                    <IconTrash aria-hidden="true" />
                                    {deletable.length > 0 ? `Delete ${deletable.length}` : "Delete"}
                                </Button>
                            </Tip>
                        )}
                    </>
                )
            }
            bare
        >
            <DataGrid
                columns={[
                    ...columns,
                    {
                        id: "actions",
                        header: "",
                        enableSorting: false,
                        enableHiding: false,
                        enableResizing: false,
                        cell: ({ row: { original: version } }) => (
                            <VersionActions
                                row={row}
                                version={version}
                                versions={versions}
                                job={runJob(version)}
                                onLive={() => setPromoting(version.number)}
                                onDelete={() => setDeleting({ doomed: [version] })}
                            />
                        ),
                    },
                ]}
                rows={ordered}
                getRowId={(version) => String(version.number)}
                initialSort={[{ id: "version", desc: true }]}
                storageKey="minibrain.model-versions.columns"
                columnPicker
                hiddenColumns={["note", "training", "duration"]}
                selectedIds={picked.map(String)}
                onSelectedIdsChange={(ids) => setPicked(ids.map(Number))}
                onOpen={(version) => router.history.push(modelVersionHref(row.key, version.number))}
                rowLabel={(version) => versionLabel(version)}
                empty={<p className="text-muted-foreground">No versions yet.</p>}
            />
            <DeployVersionDialog
                row={row}
                versions={versions}
                number={promoting}
                onOpenChange={(open) => !open && setPromoting(null)}
            />
            <DeleteVersionsDialog
                row={row}
                doomed={deleting?.doomed ?? null}
                note={deleting?.note}
                onOpenChange={(open) => !open && setDeleting(null)}
                onDeleted={(numbers) =>
                    setPicked((current) => current.filter((number) => !numbers.includes(number)))
                }
            />
        </PanelSection>
    );
}

export function VersionsTab({ row, versions }: { row: ModelRow; versions: VersionInfo[] }) {
    return (
        <PanelSections>
            <VersionsTable row={row} versions={versions} />
        </PanelSections>
    );
}
