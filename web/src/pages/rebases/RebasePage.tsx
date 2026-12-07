import {
    IconBoxMultiple,
    IconPlayerStop,
    IconRefresh,
    IconRocket,
    IconRotateClockwise,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams } from "@tanstack/react-router";
import type { ColumnDef } from "@tanstack/react-table";
import { Button, DataGrid, Link, Tip, useToast } from "obp-ui";
import { useState } from "react";
import { type ModelRow, api, unwrap } from "~/api/client";
import { useAllModels } from "~/api/queries";
import {
    REBASES_PATH,
    type RebaseDetail,
    type RebaseModelInfo,
    cancelRebase,
    rebaseKeys,
    useRebase,
} from "~/api/rebaseQueries";
import { QueryError } from "~/components/ErrorState";
import { type Fact, Facts } from "~/components/Facts";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, Page, PanelColumns, PanelSection, PanelSections } from "~/components/Section";
import { SkeletonFacts } from "~/components/Skeletons";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { modelPageHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";

import { DeployVersionFromList, type VersionToDeploy } from "../models/list/DeployVersionFromList";
import {
    CostCell,
    LatencyCell,
    ModelCell,
    RebaseStatus,
    RebaseSummary,
    RuleCell,
    ScoreCell,
    SideCell,
    isRunning,
    stateRank,
} from "./rebaseCells";

type Line = { item: RebaseModelInfo; row: ModelRow | undefined };

function columnsOf(): ColumnDef<Line, unknown>[] {
    return [
        {
            id: "model",
            header: "Model",
            meta: { description: "The custom model being rebuilt." },
            accessorFn: (line) => line.item.model_name.toLowerCase(),
            cell: ({ row }) => <ModelCell item={row.original.item} row={row.original.row} />,
        },
        {
            id: "from",
            header: "Rebuilt from",
            meta: {
                description:
                    "The version rebuilt, its live one or else its newest ready one, and the base it was on.",
            },
            accessorFn: (line) => line.item.from_base_name.toLowerCase(),
            cell: ({ row }) => (
                <SideCell
                    item={row.original.item}
                    side={row.original.item.source}
                    detail={row.original.item.from_base_name}
                />
            ),
        },
        {
            id: "version",
            header: "New version",
            meta: {
                description:
                    "The version made on the new base, with its training method or Instructions only.",
            },
            accessorFn: (line) => line.item.version?.number ?? -1,
            cell: ({ row }) => (
                <SideCell
                    item={row.original.item}
                    side={row.original.item.version}
                    detail={row.original.item.version?.method_label ?? "Instructions only"}
                />
            ),
        },
        {
            id: "status",
            header: "Status",
            meta: {
                description:
                    "Where the rebuild is, from queued to live; hover a failure or skip for its reason.",
            },
            accessorFn: (line) => stateRank(line.item),
            cell: ({ row }) => <RebaseStatus item={row.original.item} />,
        },
        {
            id: "score",
            header: "Score",
            meta: {
                description:
                    "The new version's main held-out score and its change against the rebuilt one.",
            },
            accessorFn: (line) => line.item.version?.score ?? -1,
            cell: ({ row }) => <ScoreCell item={row.original.item} />,
        },
        {
            id: "latency",
            header: "p50",
            meta: {
                description:
                    "The new version's median time to answer a row while scored, beside the rebuilt one's.",
            },
            accessorFn: (line) => line.item.version?.latency_p50_ms ?? Number.POSITIVE_INFINITY,
            cell: ({ row }) => <LatencyCell item={row.original.item} />,
        },
        {
            id: "cost",
            header: "Cost per 1M tokens",
            meta: {
                description:
                    "The new version's cost per 1M tokens beside the rebuilt one's, measured the same way.",
            },
            enableSorting: false,
            cell: ({ row }) => <CostCell item={row.original.item} />,
        },
        {
            id: "rule",
            header: "Deploy rule",
            meta: {
                description:
                    "Whether the new version passes the model's deploy rule against its live version.",
            },
            enableSorting: false,
            cell: ({ row }) => <RuleCell item={row.original.item} />,
        },
    ];
}

const COLUMNS = columnsOf();

function useRetry(rebaseId: number) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (item: RebaseModelInfo) =>
            unwrap(
                api.POST("/api/models/{name}/versions/{number}/retry", {
                    params: { path: { name: item.model, number: item.version?.number ?? 0 } },
                }),
            ),
        onSuccess: () => client.invalidateQueries({ queryKey: rebaseKeys.one(rebaseId) }),
    });
}

function useCancel(rebaseId: number) {
    const client = useQueryClient();
    const toast = useToast();
    return useMutation({
        mutationFn: (models: string[] | null) => cancelRebase(rebaseId, models),
        onSuccess: async (_, models) => {
            toast({
                title: models?.length === 1 ? "Rebuild cancelled" : "Rebuilds cancelled",
                description: "Running jobs stop at their next step; queued ones never start.",
                tone: "success",
            });
            await client.invalidateQueries({ queryKey: rebaseKeys.all });
        },
    });
}

function RowActions({
    line,
    onMakeLive,
    onCancel,
    onRetry,
    busy,
    cancelling,
    retrying,
}: {
    line: Line;
    onMakeLive: (chosen: VersionToDeploy) => void;
    onCancel: (model: string) => void;
    onRetry: (item: RebaseModelInfo) => void;
    busy: boolean;
    cancelling: boolean;
    retrying: boolean;
}) {
    const { item, row } = line;
    if (isRunning(item.state) && item.state !== "cancelling") {
        return (
            <Button
                variant="outline"
                size="sm"
                disabled={busy}
                loading={cancelling}
                onClick={() => onCancel(item.model)}
            >
                <IconPlayerStop />
                Cancel
            </Button>
        );
    }
    if ((item.state === "failed" || item.state === "cancelled") && item.version) {
        return (
            <Button
                variant="outline"
                size="sm"
                disabled={busy}
                loading={retrying}
                onClick={() => onRetry(item)}
            >
                <IconRotateClockwise />
                Retry
            </Button>
        );
    }
    if ((item.state === "passes" || item.state === "below_rule") && item.version && row) {
        const number = item.version.number;
        return (
            <Tip tip={item.promote_refusal}>
                <Button
                    size="sm"
                    variant={item.state === "passes" ? "default" : "outline"}
                    disabled={Boolean(item.promote_refusal)}
                    onClick={() => onMakeLive({ row, number })}
                >
                    <IconRocket />
                    {`Make v${number} live`}
                </Button>
            </Tip>
        );
    }
    return null;
}

function Overview({ rebase }: { rebase: RebaseDetail }) {
    const counts = rebase.counts;
    const progress: Fact[] = [
        ["Models", counts.models],
        ["Rebuilding", counts.rebuilding],
        ["Pass the deploy rule", counts.passes],
        ["Live", counts.live],
        ["Failed or cancelled", counts.failed],
        ["Skipped", counts.skipped],
    ];
    const about: Fact[] = [
        [
            "New base",
            <Link key="base" href={modelPageHref(rebase.base_model)}>
                {rebase.base_name}
            </Link>,
        ],
        ["Started", <When key="started" value={rebase.created_at} />],
        ["Started by", rebase.created_by],
        [
            "Compared on",
            "The held-out rows of the version each model rebuilds, with its own graders and deploy rule.",
        ],
    ];
    return (
        <PanelColumns>
            <PanelSection icon={IconBoxMultiple} title="Progress">
                <div className="tabular-nums">
                    <Facts items={progress} />
                </div>
            </PanelSection>
            <PanelSection icon={IconRefresh} title="About this rebase">
                <Facts items={about} />
            </PanelSection>
        </PanelColumns>
    );
}

function Loaded({ rebase }: { rebase: RebaseDetail }) {
    const can = useCan();
    const all = useAllModels();
    const [deploying, setDeploying] = useState<VersionToDeploy | null>(null);
    const cancel = useCancel(rebase.id);
    const retry = useRetry(rebase.id);
    const lines: Line[] = rebase.models.map((item) => ({
        item,
        row: all.data?.find((row) => row.kind === "custom" && row.key === item.model),
    }));
    const busy = cancel.isPending || retry.isPending;
    return (
        <Page wide>
            <PageHeader
                title={`Rebase #${rebase.id}`}
                crumbs={[
                    { label: "Models", href: modelsHref() },
                    { label: "Rebases", href: REBASES_PATH },
                    { label: `Rebase #${rebase.id}` },
                ]}
                badge={<RebaseSummary rebase={rebase} />}
                caption={`Rebuilds models on ${rebase.base_name}. Nothing goes live until you make a rebuilt version live.`}
                actions={
                    can.build &&
                    rebase.counts.rebuilding > 0 && (
                        <Button
                            variant="outline"
                            disabled={busy}
                            loading={cancel.isPending && cancel.variables === null}
                            onClick={() => cancel.mutate(null)}
                        >
                            <IconPlayerStop />
                            Cancel all rebuilds
                        </Button>
                    )
                }
            />
            <PanelSections>
                <Overview rebase={rebase} />
                <PanelSection
                    icon={IconBoxMultiple}
                    title="Models"
                    description="Each rebuilt version beside the version it was rebuilt from, scored on the same held-out rows."
                    flush
                >
                    <DataGrid
                        columns={COLUMNS}
                        rows={lines}
                        getRowId={(line) => line.item.model}
                        rowLabel={(line) => line.item.model_name}
                        initialSort={[{ id: "status", desc: false }]}
                        storageKey="minibrain.rebase.columns"
                        rowActions={
                            can.build
                                ? (line) => (
                                      <RowActions
                                          line={line}
                                          busy={busy}
                                          cancelling={
                                              cancel.isPending &&
                                              (cancel.variables === null ||
                                                  cancel.variables.includes(line.item.model))
                                          }
                                          retrying={
                                              retry.isPending &&
                                              retry.variables.model === line.item.model
                                          }
                                          onMakeLive={setDeploying}
                                          onCancel={(model) => cancel.mutate([model])}
                                          onRetry={(item) => retry.mutate(item)}
                                      />
                                  )
                                : undefined
                        }
                    />
                </PanelSection>
                <ErrorLine error={cancel.error ?? retry.error} />
            </PanelSections>
            <DeployVersionFromList chosen={deploying} onClose={() => setDeploying(null)} />
        </Page>
    );
}

export function RebasePage() {
    const { id = "" } = useParams({ strict: false }) as { id?: string };
    const number = /^\d+$/.test(id) ? Number(id) : 0;
    const found = useRebase(number);
    if (found.data) {
        return <Loaded rebase={found.data} />;
    }
    return (
        <Page wide>
            <PageHeader
                title={`Rebase #${id}`}
                crumbs={[
                    { label: "Models", href: modelsHref() },
                    { label: "Rebases", href: REBASES_PATH },
                    { label: `Rebase #${id}` },
                ]}
            />
            {found.error ? (
                <QueryError error={found.error} retry={found.refetch} />
            ) : (
                <PanelSections>
                    <PanelColumns>
                        <PanelSection icon={IconBoxMultiple} title="Progress">
                            <SkeletonFacts label="Loading the rebase" rows={4} />
                        </PanelSection>
                        <PanelSection icon={IconRefresh} title="About this rebase">
                            <SkeletonFacts label="Loading the rebase" rows={4} />
                        </PanelSection>
                    </PanelColumns>
                </PanelSections>
            )}
        </Page>
    );
}
