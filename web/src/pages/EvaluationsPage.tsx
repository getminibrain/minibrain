import { IconBox, IconFileText, IconRocket } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import {
    Button,
    DataGrid,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    FilterMenu,
    type FilterMenuSection,
    InfoTip,
    Link,
    SearchInput,
    Switch,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { type ReactNode, useMemo, useState } from "react";
import { type ModelRow, type ModelVersionRow, type VersionInfo, api, unwrap } from "~/api/client";
import { useAllModels, useVersions } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { HeadlineTable } from "~/components/HeadlineTable";
import { PageHeader } from "~/components/PageHeader";
import { modelOption } from "~/components/PublisherLogo";
import { ErrorLine, Page, Stat } from "~/components/Section";
import { SkeletonBar, SkeletonFacts } from "~/components/Skeletons";
import {
    VERSION_STATES,
    VersionState,
    versionState,
    versionStateLabel,
} from "~/components/StatusBadge";
import {
    GraderScores,
    OWN_MISTAKES,
    PresetResults,
    PromotionDecision,
    ScoredBy,
} from "~/components/models/VersionResults";
import { useCan } from "~/lib/access";
import { costText, deviceTime, headline, measuredOn, priced } from "~/lib/cost";
import { count, milliseconds, percent } from "~/lib/format";
import { checkSentence } from "~/lib/judging";
import { listHref, splitList, useListSearch } from "~/lib/listSearch";
import { metricName, metricOf } from "~/lib/metrics";
import { modelCardHref, modelPageHref } from "~/lib/modelLinks";
import { relativeTime } from "~/lib/time";
import { DataVersus } from "./data/versionData";
import { type Line, groupsOf, lineKey, linesOf, namedLike } from "./evaluations/lines";
import {
    COST_INFO,
    Change,
    type GridRow,
    flatRows,
    gridColumns,
    gridRows,
    rowLabelOf,
    sortGroups,
} from "./evaluations/rows";

const PATH = "/evaluations";
const KEYS = ["q", "model", "status", "version", "all"] as const;
const HIDDEN = ["kind", "created", "p50", "p95", "cost"];

const KIND_NAMES: Record<string, string> = { prompt: "Prompt-only" };

type Target = { slug: string; number: number };

function readTarget(value: string | undefined): Target | null {
    const at = value?.lastIndexOf("@") ?? -1;
    const number = Number(value?.slice(at + 1));
    return value && at > 0 && Number.isInteger(number)
        ? { slug: value.slice(0, at), number }
        : null;
}

function baselineOf(line: Line): ModelVersionRow | undefined {
    const earlier = (line.model.versions ?? []).filter(
        (version) =>
            version.number < line.version.number &&
            version.status === "ready" &&
            version.score !== null,
    );
    const prompts = earlier
        .filter((version) => version.kind === "prompt")
        .sort((a, b) => a.number - b.number);
    return earlier.find((version) => version.number === 0) ?? prompts[0];
}

function lineHeadline(line: Line): string | null {
    const base = baselineOf(line);
    return base ? headline(base, line.version) : null;
}

function deployable(version: ModelVersionRow): boolean {
    return (
        version.status === "ready" &&
        !version.base_refusal &&
        !version.live &&
        (version.was_live || Boolean(version.promotion?.passed))
    );
}

function blockedReason(version: ModelVersionRow): string | null {
    if (version.status !== "ready" || version.live || deployable(version)) {
        return null;
    }
    if (version.base_refusal) {
        return version.base_refusal;
    }
    const failed = (version.promotion?.checks ?? []).filter((check) => !check.passed);
    return failed.map(checkSentence).join(" ") || "It doesn't meet the deploy rule.";
}

function FactGroup({
    title,
    note,
    children,
}: { title: string; note?: string; children: ReactNode }) {
    return (
        <section className="flex flex-col gap-3 rounded-lg border p-4">
            <h3 className="text-base font-semibold">{title}</h3>
            <div className="grid grid-cols-2 gap-x-6 gap-y-3">{children}</div>
            {note && <p className="text-sm text-muted-foreground">{note}</p>}
        </section>
    );
}

export function DeployButton({
    version,
    size,
    disabled,
    loading,
    onDeploy,
}: {
    version: ModelVersionRow;
    size?: "xs";
    disabled?: boolean;
    loading: boolean;
    onDeploy: () => void;
}) {
    const reason = blockedReason(version);
    if (reason === null) {
        return deployable(version) ? (
            <Button
                variant={size ? "outline" : "default"}
                size={size}
                disabled={disabled}
                loading={loading}
                onClick={onDeploy}
            >
                <IconRocket />
                {`Deploy v${version.number}`}
            </Button>
        ) : null;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="inline-flex">
                    <Button variant="outline" size={size} disabled>
                        <IconRocket />
                        {`Deploy v${version.number}`}
                    </Button>
                </span>
            </TooltipTrigger>
            <TooltipContent>
                {version.base_refusal ?? `It can't go live yet. ${reason}`}
            </TooltipContent>
        </Tooltip>
    );
}

export function usePromote() {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (target: Target) =>
            unwrap(
                api.POST("/api/models/{name}/versions/{number}/promote", {
                    params: { path: { name: target.slug, number: target.number } },
                }),
            ),
        onSuccess: () => client.invalidateQueries(),
    });
}

type Mistake = VersionInfo["mistakes"][number];

const MISTAKE_COLUMNS: ColumnDef<Mistake, unknown>[] = [
    {
        header: "Input",
        accessorKey: "input",
        enableSorting: false,
        cell: (info) => (
            <span className="line-clamp-2 min-w-56 whitespace-normal">
                {String(info.getValue())}
            </span>
        ),
    },
    {
        header: "Expected",
        accessorKey: "gold",
        cell: (info) => <span className="font-mono">{String(info.getValue())}</span>,
    },
    {
        header: "Got",
        accessorKey: "output",
        cell: (info) => (
            <span className="font-mono text-destructive">{String(info.getValue())}</span>
        ),
    },
];

function VersionDetail({ line, onDone }: { line: Line; onDone: () => void }) {
    const versions = useVersions(line.model.key);
    const promote = usePromote();
    const can = useCan();
    const info = versions.data?.find((item) => item.number === line.version.number);
    const { model, version } = line;
    const kind = KIND_NAMES[version.kind] ?? version.kind;
    const summary = info?.headline?.text ?? lineHeadline(line);
    const cost = info?.cost ?? version.cost;
    return (
        <>
            <DialogHeader>
                <div className="flex items-center gap-3">
                    <DialogTitle>{`${model.name} v${version.number}`}</DialogTitle>
                    <VersionState version={version} />
                </div>
                <DialogDescription>{`${kind} · created ${relativeTime(version.created_at)}`}</DialogDescription>
            </DialogHeader>
            {summary && <p className="text-base font-semibold tabular-nums">{summary}</p>}
            {info?.headline &&
                (info.headline.live || info.headline.baseline || info.headline.reference) && (
                    <HeadlineTable
                        version={info.headline.version}
                        live={info.headline.live}
                        baseline={info.headline.baseline}
                        reference={info.headline.reference}
                    />
                )}
            <div className="grid gap-4 sm:grid-cols-2">
                <FactGroup title="Quality">
                    <Stat
                        label={`Held-out ${metricName(info?.main_metric).toLowerCase()}`}
                        value={percent(info?.score)}
                    />
                    <Stat label="vs live" value={<Change line={line} />} />
                    <Stat
                        label="Test set"
                        value={percent(metricOf(info?.golden, info?.main_metric))}
                    />
                    <Stat label="Invalid answers" value={percent(info?.held_out?.invalid_rate)} />
                    <Stat
                        label="Data vs live"
                        value={
                            <DataVersus
                                versions={versions.data}
                                number={version.number}
                                against={line.live?.number}
                            />
                        }
                    />
                </FactGroup>
                <FactGroup
                    title="Speed and cost"
                    note={cost?.device_name ? measuredOn(cost) : undefined}
                >
                    <Stat label="p50" value={milliseconds(info?.latency_p50_ms)} />
                    <Stat label="p95" value={milliseconds(info?.latency_p95_ms)} />
                    <Stat
                        label="GPU time / 1M tokens"
                        value={
                            <span className="inline-flex items-center gap-1">
                                {deviceTime(cost)}
                                <InfoTip label="How cost is measured">{COST_INFO}</InfoTip>
                            </span>
                        }
                    />
                    {priced(cost) && <Stat label="Cost / 1M tokens" value={costText(cost)} />}
                    <Stat label="Prompt tokens" value={count(info?.prompt_tokens)} />
                    <Stat label="Output tokens" value={count(cost?.completion_tokens)} />
                </FactGroup>
            </div>
            {info?.held_out && <GraderScores split={info.held_out} main={info.main_metric} />}
            {info && <ScoredBy version={info} />}
            {info?.promotion && <PromotionDecision decision={info.promotion} />}
            {info && <PresetResults slug={model.key} version={info} />}
            {info && !OWN_MISTAKES.has(info.view ?? "") && info.mistakes.length > 0 && (
                <div className="flex min-w-0 flex-col gap-2">
                    <div>
                        <h3 className="text-base font-semibold">Mistakes</h3>
                        <p className="text-sm text-muted-foreground">
                            Up to 20 held-out rows it got wrong.
                        </p>
                    </div>
                    <DataGrid columns={MISTAKE_COLUMNS} rows={info.mistakes} maxHeight="280px" />
                </div>
            )}
            <ErrorLine error={versions.error ?? promote.error} />
            <DialogFooter>
                <Button variant="outline" asChild>
                    <Link href={modelPageHref(model.key)}>
                        <IconBox />
                        Model details
                    </Link>
                </Button>
                <Button variant="outline" asChild>
                    <Link href={modelCardHref(model.key, version.number)}>
                        <IconFileText />
                        Model card
                    </Link>
                </Button>
                {can.build && (
                    <DeployButton
                        version={version}
                        loading={promote.isPending}
                        onDeploy={() =>
                            promote.mutate(
                                { slug: model.key, number: version.number },
                                { onSuccess: onDone },
                            )
                        }
                    />
                )}
            </DialogFooter>
        </>
    );
}

function VersionDialog({
    target,
    line,
    loading,
    onClose,
}: {
    target: Target | null;
    line: Line | undefined;
    loading: boolean;
    onClose: () => void;
}) {
    return (
        <Dialog open={target !== null} onOpenChange={(open) => !open && onClose()}>
            <DialogContent className="sm:max-w-3xl sm:has-[[data-wide]]:max-w-5xl">
                {line ? (
                    <VersionDetail line={line} onDone={onClose} />
                ) : (
                    <>
                        <DialogHeader>
                            <DialogTitle>
                                {target ? `${target.slug} v${target.number}` : ""}
                            </DialogTitle>
                            {loading ? (
                                <SkeletonBar className="w-72" />
                            ) : (
                                <DialogDescription>
                                    This version is not on this install.
                                </DialogDescription>
                            )}
                        </DialogHeader>
                        {loading && <SkeletonFacts label="Loading the version" rows={6} />}
                    </>
                )}
            </DialogContent>
        </Dialog>
    );
}

function Empty({
    filtering,
    grouped,
    onClear,
}: {
    filtering: boolean;
    grouped: boolean;
    onClear: () => void;
}) {
    if (filtering) {
        return (
            <div className="flex flex-wrap items-center gap-2">
                <p className="text-muted-foreground">
                    {grouped
                        ? "No models match these filters."
                        : "No versions match these filters."}
                </p>
                <Button variant="outline" onClick={onClear}>
                    Clear filters
                </Button>
            </div>
        );
    }
    return (
        <p className="text-muted-foreground">
            No versions yet. Score or train one from{" "}
            <Link href="/training" className="text-primary hover:underline">
                Training
            </Link>
            .
        </p>
    );
}

function plural(total: number, word: string): string {
    return `${count(total)} ${word}${total === 1 ? "" : "s"}`;
}

function filterSections({
    models,
    all,
    chosenModels,
    statuses,
    update,
}: {
    models: ModelRow[];
    all: Line[];
    chosenModels: string[];
    statuses: string[];
    update: (patch: { model?: string; status?: string }) => void;
}): FilterMenuSection[] {
    return [
        {
            kind: "options",
            key: "status",
            title: "Status",
            options: VERSION_STATES.map((state) => ({
                value: state,
                label: versionStateLabel(state),
                count: all.filter((line) => versionState(line.version) === state).length,
            })),
            value: statuses,
            onValueChange: (next) => update({ status: next.join(",") }),
        },
        {
            kind: "options",
            key: "model",
            title: "Model",
            options: models
                .filter((row) => row.kind === "custom")
                .map((row) =>
                    modelOption({
                        value: row.key,
                        label: row.name,
                        publisher: row.publisher,
                        count: row.versions?.length ?? 0,
                    }),
                ),
            value: chosenModels,
            onValueChange: (next) => update({ model: next.join(",") }),
        },
    ];
}

export function EvaluationsPage() {
    const { search, update } = useListSearch(PATH, KEYS);
    const models = useAllModels();
    const promote = usePromote();
    const can = useCan();
    const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
    const [sorting, setSorting] = useState<SortingState>([]);
    const grouped = search.all !== "1";
    const all = useMemo(() => linesOf(models.data ?? []), [models.data]);
    const chosenModels = splitList(search.model);
    const statuses = splitList(search.status);
    const text = search.q ?? "";
    const visible = all.filter(
        (line) =>
            namedLike(line.model, text) &&
            (chosenModels.length === 0 || chosenModels.includes(line.model.key)) &&
            (statuses.length === 0 || statuses.includes(versionState(line.version))),
    );
    const filtering = chosenModels.length + statuses.length > 0 || text.trim() !== "";
    const target = readTarget(search.version);
    const opened = target
        ? all.find(
              (line) => line.model.key === target.slug && line.version.number === target.number,
          )
        : undefined;
    const groups = groupsOf(visible);
    const columns = useMemo(
        () =>
            gridColumns({
                grouped,
                href: (line) => listHref(PATH, { ...search, version: lineKey(line) }),
                action: (line) =>
                    can.build && deployable(line.version) ? (
                        <DeployButton
                            version={line.version}
                            size="xs"
                            disabled={promote.isPending}
                            loading={
                                promote.isPending &&
                                promote.variables.slug === line.model.key &&
                                promote.variables.number === line.version.number
                            }
                            onDeploy={() =>
                                promote.mutate({
                                    slug: line.model.key,
                                    number: line.version.number,
                                })
                            }
                        />
                    ) : null,
            }),
        [grouped, search, can.build, promote],
    );
    const rows: GridRow[] = grouped
        ? gridRows(sortGroups(groups, sorting), expanded)
        : flatRows(visible);
    const toggle = (key: string) =>
        setExpanded((current) => {
            const next = new Set(current);
            if (!next.delete(key)) {
                next.add(key);
            }
            return next;
        });
    const clearFilters = () => update({ model: "", status: "" });
    const clear = () => update({ q: "", model: "", status: "" });
    const modelCount = new Set(all.map((line) => line.model.key)).size;
    const summary = grouped
        ? `${count(groups.length)} of ${plural(modelCount, "model")}`
        : `${count(visible.length)} of ${plural(all.length, "version")}`;
    return (
        <Page wide>
            <PageHeader
                title="Evaluations"
                caption="Every model's live version and its latest candidate, scored by its graders on held-out rows. Open a model for all its versions. A version goes live only when it meets its model's deploy rule."
            />
            <div className="flex flex-wrap items-center gap-2">
                <SearchInput
                    aria-label="Search models"
                    placeholder="Search by model name"
                    value={text}
                    onValueChange={(q) => update({ q })}
                    className="w-full min-w-48 max-w-xs flex-1"
                />
                <FilterMenu
                    align="start"
                    sections={filterSections({
                        models: models.data ?? [],
                        all,
                        chosenModels,
                        statuses,
                        update,
                    })}
                    onClear={clearFilters}
                    summary={summary}
                />
                {filtering && (
                    <Button variant="ghost" onClick={clear}>
                        Clear filters
                    </Button>
                )}
                <label htmlFor="all-versions" className="ml-auto flex items-center gap-2">
                    <Switch
                        id="all-versions"
                        checked={!grouped}
                        onCheckedChange={(checked) => update({ all: checked ? "1" : "" })}
                    />
                    One row per version
                </label>
            </div>
            <ErrorLine error={(models.data ? models.error : null) ?? promote.error} />
            <DataGrid
                key={grouped ? "models" : "versions"}
                columns={columns}
                rows={rows}
                loading={models.isLoading}
                loadingLabel="Loading evaluations"
                loadingLines={2}
                getRowId={(row) => row.id}
                initialSort={grouped ? [] : [{ id: "scored", desc: true }]}
                sorting={grouped ? sorting : undefined}
                onSortingChange={grouped ? setSorting : undefined}
                storageKey="minibrain.evaluations.columns"
                hiddenColumns={HIDDEN}
                columnPicker
                onOpen={(row) =>
                    row.type === "model"
                        ? toggle(row.group.model.key)
                        : update({ version: lineKey(row.line) })
                }
                rowLabel={rowLabelOf}
                empty={
                    models.error && !models.data ? (
                        <SectionError error={models.error} retry={models.refetch} />
                    ) : (
                        <Empty filtering={filtering} grouped={grouped} onClear={clear} />
                    )
                }
            />
            <VersionDialog
                target={target}
                line={opened}
                loading={models.isLoading}
                onClose={() => update({ version: "" })}
            />
        </Page>
    );
}
