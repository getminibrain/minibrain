import { IconArrowsLeftRight } from "@tabler/icons-react";
import { useParams, useRouter } from "@tanstack/react-router";
import {
    Busy,
    Button,
    Card,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import type { ReactNode } from "react";
import type { DatasetSummary } from "~/api/client";
import {
    type DatasetVersionDiff,
    type DatasetVersionInfo,
    useDatasetVersionDiff,
    useDatasetVersions,
} from "~/api/dataQueries";
import { useDatasets } from "~/api/queries";
import { NotFoundState, SectionError } from "~/components/ErrorState";
import { type Crumb, PageHeader } from "~/components/PageHeader";
import { Redirect } from "~/components/Redirect";
import { ErrorLine, Page, PanelColumns, PanelSections, SkeletonPanel } from "~/components/Section";
import { SkeletonFacts, SkeletonRows, SkeletonText } from "~/components/Skeletons";
import { When } from "~/components/When";
import { count } from "~/lib/format";
import { openWarnings, takenAt, versionTitle } from "./DatasetVersions";
import {
    DATASETS_GROUP,
    DATA_PATH,
    compareRangeOf,
    datasetCompareHref,
    datasetHref,
    itemHref,
} from "./catalogue";
import { ChangedRows, HowMade, LabelShifts, signed, tag } from "./compareSections";

function crumbsOf(dataset: DatasetSummary | undefined, slug: string, title: string): Crumb[] {
    return [
        { label: "Data", href: DATA_PATH },
        { label: "Datasets", href: itemHref(DATASETS_GROUP) },
        { label: dataset?.name ?? slug, href: datasetHref(slug) },
        { label: title },
    ];
}

function VersionSelect({
    label,
    value,
    other,
    versions,
    onPick,
}: {
    label: string;
    value: number;
    other: number;
    versions: DatasetVersionInfo[];
    onPick: (number: number) => void;
}) {
    const latest = versions[0]?.number ?? undefined;
    const choices = versions.filter(
        (item): item is DatasetVersionInfo & { number: number } =>
            typeof item.number === "number" && item.number !== other,
    );
    return (
        <Select value={String(value)} onValueChange={(next) => onPick(Number(next))}>
            <SelectTrigger aria-label={`${label} version`} className="w-auto min-w-36">
                <span className="text-muted-foreground">{label}</span>
                <SelectValue className="flex-1 text-left tabular-nums" />
            </SelectTrigger>
            <SelectContent>
                {choices.map((item) => (
                    <SelectItem key={item.id} value={String(item.number)}>
                        <span className="tabular-nums">{versionTitle(item.number, latest)}</span>
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function Pickers({
    slug,
    from,
    to,
    versions,
}: {
    slug: string;
    from: number;
    to: number;
    versions: DatasetVersionInfo[];
}) {
    const router = useRouter();
    const go = (next: [number, number]) =>
        router.history.replace(datasetCompareHref(slug, next[0], next[1]));
    return (
        <>
            <VersionSelect
                label="From"
                value={from}
                other={to}
                versions={versions}
                onPick={(number) => go([number, to])}
            />
            <Tooltip>
                <TooltipTrigger asChild>
                    <Button
                        variant="outline"
                        size="icon"
                        aria-label="Swap the versions"
                        onClick={() => go([to, from])}
                    >
                        <IconArrowsLeftRight />
                    </Button>
                </TooltipTrigger>
                <TooltipContent>Swap the versions</TooltipContent>
            </Tooltip>
            <VersionSelect
                label="To"
                value={to}
                other={from}
                versions={versions}
                onPick={(number) => go([from, number])}
            />
        </>
    );
}

function Fact({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
    return (
        <div className="flex min-w-0 flex-col gap-0.5 px-panel py-4">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="truncate text-base font-semibold tabular-nums">{value}</dd>
            {note && <dd className="text-sm text-muted-foreground tabular-nums">{note}</dd>}
        </div>
    );
}

function checksShort(datasetVersion: DatasetVersionInfo): string {
    const open = openWarnings(datasetVersion);
    if (open === undefined) {
        return "Not run";
    }
    if (open === 0) {
        return "Passed";
    }
    return open === 1 ? "1 warning" : `${count(open)} warnings`;
}

function Arrow() {
    return <span className="px-1.5 font-normal text-muted-foreground">→</span>;
}

function labelNote(diff: DatasetVersionDiff): string {
    const added = diff.labels.filter((item) => item.before === 0).length;
    const gone = diff.labels.filter((item) => item.after === 0).length;
    const parts = [added > 0 && `${count(added)} new`, gone > 0 && `${count(gone)} gone`].filter(
        Boolean,
    );
    return parts.length > 0 ? parts.join(", ") : "Same labels";
}

function Saved({ datasetVersion }: { datasetVersion: DatasetVersionInfo }) {
    return (
        <Fact
            label={`${tag(datasetVersion)} saved`}
            value={<When value={takenAt(datasetVersion)} />}
            note={datasetVersion.taken_by ? `by ${datasetVersion.taken_by}` : undefined}
        />
    );
}

function HeaderFacts({
    diff,
    from,
    to,
}: {
    diff: DatasetVersionDiff;
    from: DatasetVersionInfo;
    to: DatasetVersionInfo;
}) {
    const changed = diff.labels.filter((item) => item.before !== item.after).length;
    const checked = openWarnings(from) !== undefined || openWarnings(to) !== undefined;
    const delta = to.rows - from.rows;
    return (
        <Card className="py-0">
            <dl className="grid grid-cols-[minmax(0,1.4fr)_repeat(4,minmax(0,1fr))] divide-x">
                <Fact
                    label="Rows"
                    value={
                        <>
                            {count(from.rows)}
                            <Arrow />
                            {count(to.rows)}
                            <span className="pl-2 font-normal text-muted-foreground">
                                {signed(delta)}
                            </span>
                        </>
                    }
                    note={`${count(diff.added)} added, ${count(diff.removed)} removed, ${count(diff.relabelled)} relabelled`}
                />
                <Fact
                    label="Labels changed"
                    value={`${count(changed)} of ${count(diff.labels.length)}`}
                    note={labelNote(diff)}
                />
                {checked ? (
                    <Fact
                        label="Checks"
                        value={
                            <>
                                {checksShort(from)}
                                <Arrow />
                                {checksShort(to)}
                            </>
                        }
                    />
                ) : (
                    <Fact label="Checks" value="Not run" note="Neither version was checked" />
                )}
                <Saved datasetVersion={from} />
                <Saved datasetVersion={to} />
            </dl>
        </Card>
    );
}

function Comparison({
    dataset,
    versions,
    from,
    to,
}: {
    dataset: DatasetSummary;
    versions: DatasetVersionInfo[];
    from: DatasetVersionInfo & { number: number };
    to: DatasetVersionInfo & { number: number };
}) {
    const diff = useDatasetVersionDiff(from.id, to.id);
    const title = `Compare v${from.number} → v${to.number}`;
    return (
        <Page wide>
            <PageHeader
                title={title}
                crumbs={crumbsOf(dataset, dataset.slug, title)}
                caption={`What changed in the rows of ${dataset.name} that a model trains on.`}
                actions={
                    <Pickers
                        slug={dataset.slug}
                        from={from.number}
                        to={to.number}
                        versions={versions}
                    />
                }
            />
            {diff.error ? (
                <SectionError error={diff.error} retry={diff.refetch} />
            ) : !diff.data ? (
                <p className="text-muted-foreground">Comparing…</p>
            ) : (
                <>
                    <HeaderFacts diff={diff.data} from={from} to={to} />
                    <PanelSections>
                        <PanelColumns>
                            <LabelShifts diff={diff.data} from={from} to={to} />
                            <HowMade from={from} to={to} columns={diff.data.columns} />
                        </PanelColumns>
                        <ChangedRows diff={diff.data} from={from} to={to} />
                    </PanelSections>
                </>
            )}
        </Page>
    );
}

function numbered(
    versions: DatasetVersionInfo[],
    number: number | undefined,
): (DatasetVersionInfo & { number: number }) | undefined {
    const found = versions.find((item) => item.number === number);
    return found && typeof found.number === "number"
        ? (found as DatasetVersionInfo & { number: number })
        : undefined;
}

export function DatasetComparePage() {
    const { slug = "", range } = useParams({ strict: false }) as {
        slug?: string;
        range?: string;
    };
    const pair = compareRangeOf(range);
    const datasets = useDatasets();
    const versions = useDatasetVersions(slug);
    const dataset = datasets.data?.find((item) => item.slug === slug);
    const list = versions.data ?? [];
    const from = numbered(list, pair?.[0]);
    const to = numbered(list, pair?.[1]);
    if (dataset && from && to) {
        return <Comparison dataset={dataset} versions={list} from={from} to={to} />;
    }
    const title = pair ? `Compare v${pair[0]} → v${pair[1]}` : "Compare";
    const loading = datasets.isLoading || versions.isLoading;
    const error = datasets.error ?? versions.error;
    return (
        <Page wide>
            <PageHeader title={title} crumbs={crumbsOf(dataset, slug, title)} />
            {loading ? (
                <Busy label="Loading the comparison">
                    <PanelSections>
                        <SkeletonPanel>
                            <SkeletonFacts rows={4} />
                        </SkeletonPanel>
                        <SkeletonPanel flush>
                            <SkeletonRows rows={5} columns={["fill", "w-20", "w-20"]} />
                        </SkeletonPanel>
                    </PanelSections>
                </Busy>
            ) : error ? (
                <ErrorLine
                    error={error}
                    onRetry={() => Promise.all([datasets.refetch(), versions.refetch()])}
                />
            ) : !dataset ? (
                <NotFoundState
                    heading="h2"
                    title="Dataset not found"
                    primary={{ label: "Go to Data", href: DATA_PATH }}
                >
                    No dataset matches this link. It may have been deleted or renamed.
                </NotFoundState>
            ) : (
                <NotFoundState
                    heading="h2"
                    title="Version not found"
                    primary={{ label: `Go to ${dataset.name}`, href: datasetHref(slug) }}
                >
                    {pair
                        ? `${dataset.name} has no version ${!from ? pair[0] : pair[1]}. It may have been removed.`
                        : "A comparison link names two versions, as in compare/1...2."}
                </NotFoundState>
            )}
        </Page>
    );
}

export function compareParamOf(search: string): [number, number] | null {
    const value = new URLSearchParams(search).get("compare");
    const found = /^(\d+)~(\d+)$/.exec(value ?? "");
    return found ? [Number(found[1]), Number(found[2])] : null;
}

export function OldCompareLink({ slug, ids }: { slug: string; ids: [number, number] }) {
    const versions = useDatasetVersions(slug);
    if (!versions.data && !versions.error) {
        return <SkeletonText label="Loading versions" lines={2} className="px-6 py-4" />;
    }
    const list = versions.data ?? [];
    const [from, to] = ids.map((id) => list.find((item) => item.id === id)?.number);
    return (
        <Redirect
            to={
                typeof from === "number" && typeof to === "number"
                    ? datasetCompareHref(slug, from, to)
                    : datasetHref(slug)
            }
        />
    );
}
