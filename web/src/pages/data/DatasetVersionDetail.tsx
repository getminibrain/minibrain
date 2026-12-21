import { IconChevronDown, IconGitCompare, IconSchool, IconTable } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    CodeBlock,
    DataGrid,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
    Link,
} from "obp-ui";
import { useState } from "react";
import type { DatasetSummary } from "~/api/client";
import {
    type DatasetVersionInfo,
    damagedFile,
    useDatasetVersionRows,
    useDatasetVersionStats,
    useDatasetVersions,
} from "~/api/dataQueries";
import { useAllModels } from "~/api/queries";
import { BlockedButton } from "~/components/BlockedButton";
import { NotFoundState } from "~/components/ErrorState";
import { PublisherLogo } from "~/components/PublisherLogo";
import { ErrorLine } from "~/components/Section";
import { SkeletonDetail } from "~/components/Skeletons";
import { count } from "~/lib/format";
import { modelVersionHref, trainHref } from "~/lib/modelLinks";
import { relativeTime } from "~/lib/time";
import { ChecksList, checksCaption } from "./Checks";
import {
    LABEL_BALANCE_TIP,
    PREVIEW_COLUMNS,
    SavedLabelBalance,
    SplitFacts,
    modelsOf,
    rowSummary,
} from "./DatasetDetail";
import { PathLinks } from "./DatasetFolders";
import { VersionPicker, takenAt } from "./DatasetVersions";
import { RowsPreview } from "./RowsPreview";
import { sampleText } from "./SampleOffer";
import {
    DEFAULT_VIEW,
    StepEffectList,
    TranscriptsView,
    type Viewpoint,
    useVersionTranscripts,
} from "./Transcripts";
import { VersionIntegrity } from "./VersionIntegrity";
import { type FolderIndex, datasetCompareHref, datasetHref } from "./catalogue";
import {
    AboutPart,
    DescriptionPart,
    Fact,
    Facts,
    ItemHeader,
    ItemMenu,
    SplitDetail,
    modelHref,
    useModelNames,
} from "./parts";
import { ANSWER, answerRecord } from "./roles";

const MAX_ROWS = 500;
const FIRST_ROWS = 20;

function newModelHref(slug: string, datasetVersion: DatasetVersionInfo): string {
    const search = new URLSearchParams({ dataset: slug, data: String(datasetVersion.id) });
    return `/models/new?${search.toString()}`;
}

function TrainFrom({
    dataset,
    datasetVersion,
}: {
    dataset: DatasetSummary;
    datasetVersion: DatasetVersionInfo;
}) {
    const nameOf = useModelNames();
    const label = `Train from v${datasetVersion.number}`;
    if (datasetVersion.too_few_rows) {
        return (
            <BlockedButton reason={datasetVersion.too_few_rows}>
                <IconSchool />
                {label}
            </BlockedButton>
        );
    }
    const fresh = newModelHref(dataset.slug, datasetVersion);
    if (dataset.models.length === 0) {
        return (
            <Button asChild>
                <Link href={fresh}>
                    <IconSchool />
                    {label}
                </Link>
            </Button>
        );
    }
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button>
                    <IconSchool />
                    {label}
                    <IconChevronDown aria-hidden="true" />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
                {dataset.models.map((slug) => (
                    <DropdownMenuItem key={slug} asChild>
                        <Link href={trainHref(slug, { data: datasetVersion.id })}>
                            <span className="truncate">{nameOf(slug)}</span>
                        </Link>
                    </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                    <Link href={fresh}>New model…</Link>
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

function VersionStats({
    datasetVersion,
    stats,
}: {
    datasetVersion: DatasetVersionInfo;
    stats: ReturnType<typeof useDatasetVersionStats>;
}) {
    const quality = stats.data?.quality;
    const notes = [
        datasetVersion.sample ? sampleText(datasetVersion.sample) : null,
        datasetVersion.too_few_rows ?? null,
    ].filter((note): note is string => Boolean(note));
    return (
        <AboutPart title="Overview">
            <Facts>
                <Fact label="Rows" value={count(quality?.rows ?? datasetVersion.rows)} />
                <Fact
                    label="Labels"
                    value={count(quality?.labels ?? datasetVersion.labels.length)}
                />
                <Fact label="Sources" value={count(datasetVersion.sources ?? 0)} />
                <SplitFacts splits={datasetVersion.counts} />
            </Facts>
            {notes.map((note) => (
                <p key={note} className="text-sm text-muted-foreground tabular-nums">
                    {note}
                </p>
            ))}
        </AboutPart>
    );
}

function SavedQuery({ sql }: { sql: string | null | undefined }) {
    return (
        <AboutPart title="Query" tip="The query this version was saved with.">
            {sql ? (
                <CodeBlock
                    code={sql}
                    language="sql"
                    copyLabel="Copy the query"
                    wrap
                    className="max-h-56"
                />
            ) : (
                <p className="text-muted-foreground">This version does not keep its query.</p>
            )}
        </AboutPart>
    );
}

function trainedBy(datasetVersion: DatasetVersionInfo): [string, number[]][] {
    const found = new Map<string, number[]>();
    for (const tag of datasetVersion.versions) {
        const [slug, number] = tag.split("@");
        found.set(slug, [...(found.get(slug) ?? []), Number(number)]);
    }
    return [...found.entries()].map(([slug, numbers]) => [slug, numbers.sort((a, b) => a - b)]);
}

function VersionUsedBy({ datasetVersion }: { datasetVersion: DatasetVersionInfo }) {
    const nameOf = useModelNames();
    const models = useAllModels();
    const avatarOf = (slug: string) =>
        (models.data ?? []).find((row) => row.key === slug)?.avatar ?? null;
    const used = trainedBy(datasetVersion);
    return (
        <AboutPart title="Used by" tip="Model versions that trained or scored on this version.">
            {used.length === 0 ? (
                <p className="text-muted-foreground">No model version uses it.</p>
            ) : (
                <ul className="flex flex-col">
                    {used.map(([slug, numbers]) => (
                        <li key={slug} className="flex h-8 items-center gap-2">
                            <PublisherLogo
                                name={nameOf(slug)}
                                custom
                                avatar={avatarOf(slug)}
                                size="sm"
                            />
                            <Link
                                href={modelHref(slug)}
                                className="min-w-0 flex-1 truncate text-primary hover:underline"
                            >
                                {nameOf(slug)}
                            </Link>
                            <span className="flex shrink-0 gap-2 tabular-nums">
                                {numbers.map((number) => (
                                    <Link
                                        key={number}
                                        href={modelVersionHref(slug, number)}
                                        className="text-primary hover:underline"
                                    >
                                        {`v${number}`}
                                    </Link>
                                ))}
                            </span>
                        </li>
                    ))}
                </ul>
            )}
        </AboutPart>
    );
}

function VersionTranscripts({
    datasetVersion,
    models,
}: {
    datasetVersion: DatasetVersionInfo;
    models: { slug: string; name: string }[];
}) {
    const [view, setView] = useState<Viewpoint>(DEFAULT_VIEW);
    const found = useVersionTranscripts(datasetVersion.id, view, true);
    return (
        <TranscriptsView
            data={found.data}
            loading={found.isFetching}
            error={found.error}
            models={models}
            onView={setView}
        />
    );
}

function AppliedSteps({ datasetVersion }: { datasetVersion: DatasetVersionInfo }) {
    const steps = datasetVersion.steps ?? [];
    return (
        <AboutPart
            title="Steps"
            tip="The built-in steps the rows went through when this version was saved."
        >
            {steps.length === 0 ? (
                <p className="text-muted-foreground">
                    None. The rows are as the query returned them.
                </p>
            ) : (
                <StepEffectList steps={steps} />
            )}
        </AboutPart>
    );
}

function VersionPreview({
    datasetVersion,
    models,
}: {
    datasetVersion: DatasetVersionInfo;
    models: { slug: string; name: string }[];
}) {
    const [limit, setLimit] = useState(FIRST_ROWS);
    const rows = useDatasetVersionRows(datasetVersion.id, limit);
    const records = rows.data?.rows ?? [];
    const empty = "This version holds no rows.";
    return (
        <RowsPreview
            controlsBelow
            records={records.map(answerRecord)}
            total={rows.data?.total}
            loading={rows.isLoading}
            error={rows.error}
            onRetry={rows.refetch}
            marked={[ANSWER]}
            summary={rowSummary}
            empty={empty}
            onMore={
                limit < MAX_ROWS
                    ? () => setLimit((current) => Math.min(MAX_ROWS, current + 100))
                    : undefined
            }
            loadingMore={rows.isPlaceholderData}
            table={
                <DataGrid
                    columns={PREVIEW_COLUMNS}
                    rows={records}
                    loading={rows.isLoading}
                    loadingLabel="Loading rows"
                    loadingRows={6}
                    maxHeight="100%"
                    empty={empty}
                />
            }
            example={<VersionTranscripts datasetVersion={datasetVersion} models={models} />}
        />
    );
}

function ViewingNotice({ number, latest, slug }: { number: number; latest: number; slug: string }) {
    return (
        <p className="text-muted-foreground tabular-nums">
            {`Viewing v${number} of ${latest} · `}
            <Link href={datasetHref(slug)} className="text-primary hover:underline">
                Go to latest
            </Link>
        </p>
    );
}

function SavedVersion({
    dataset,
    datasetVersion,
    versions,
    index,
}: {
    dataset: DatasetSummary;
    datasetVersion: DatasetVersionInfo;
    versions: DatasetVersionInfo[];
    index: FolderIndex;
}) {
    const stats = useDatasetVersionStats(datasetVersion.id);
    const firstRows = useDatasetVersionRows(datasetVersion.id, FIRST_ROWS);
    const router = useRouter();
    const latest = versions[0];
    const number = datasetVersion.number ?? 0;
    const isLatest = latest?.id === datasetVersion.id;
    const folderId = dataset.folder_id ?? null;
    const header = (
        <ItemHeader
            title={dataset.name}
            icon={<IconTable />}
            described={dataset}
            detail={
                <>
                    {`v${number} saved ${relativeTime(takenAt(datasetVersion))}`}
                    {folderId !== null && (
                        <>
                            {" · in "}
                            <PathLinks index={index} folderId={folderId} />
                        </>
                    )}
                </>
            }
            actions={
                <>
                    <VersionPicker slug={dataset.slug} current={number} versions={versions} />
                    <TrainFrom dataset={dataset} datasetVersion={datasetVersion} />
                    <ItemMenu name={`${dataset.name} v${number}`}>
                        <DropdownMenuItem
                            disabled={isLatest || !latest}
                            onSelect={() =>
                                latest?.number &&
                                router.history.push(
                                    datasetCompareHref(dataset.slug, number, latest.number),
                                )
                            }
                        >
                            <IconGitCompare />
                            Compare with latest
                        </DropdownMenuItem>
                    </ItemMenu>
                </>
            }
        />
    );
    const about = (
        <>
            <ViewingNotice number={number} latest={latest?.number ?? number} slug={dataset.slug} />
            <VersionStats datasetVersion={datasetVersion} stats={stats} />
            <DescriptionPart text={dataset.description} />
            <AboutPart title="Data quality" tip={checksCaption(datasetVersion) || undefined}>
                <ChecksList datasetVersion={datasetVersion} dataset={dataset.slug} readOnly />
            </AboutPart>
            <SavedQuery sql={datasetVersion.sql} />
            <AppliedSteps datasetVersion={datasetVersion} />
            <AboutPart title="Label balance" tip={LABEL_BALANCE_TIP}>
                <SavedLabelBalance saved stats={stats} />
            </AboutPart>
            <VersionUsedBy datasetVersion={datasetVersion} />
            <VersionIntegrity
                datasetVersion={datasetVersion}
                damage={damagedFile(firstRows.error)}
            />
        </>
    );
    return (
        <SplitDetail
            header={header}
            about={about}
            preview={<VersionPreview datasetVersion={datasetVersion} models={modelsOf(dataset)} />}
        />
    );
}

export function DatasetVersionDetail({
    dataset,
    number,
    index,
}: {
    dataset: DatasetSummary;
    number: number;
    index: FolderIndex;
}) {
    const versions = useDatasetVersions(dataset.slug);
    const rows = versions.data ?? [];
    const found = rows.find((item) => item.number === number);
    if (versions.isLoading) {
        return <SkeletonDetail label="Loading the version" className="p-6" />;
    }
    if (versions.error) {
        return (
            <div className="p-6">
                <ErrorLine error={versions.error} onRetry={versions.refetch} />
            </div>
        );
    }
    if (!found) {
        return (
            <NotFoundState
                heading="h2"
                title="Version not found"
                primary={{ label: "Go to latest", href: datasetHref(dataset.slug) }}
            >
                {`${dataset.name} has no version ${number}. It may never have been saved.`}
            </NotFoundState>
        );
    }
    return <SavedVersion dataset={dataset} datasetVersion={found} versions={rows} index={index} />;
}
