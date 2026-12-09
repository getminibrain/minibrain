import {
    IconBrandAws,
    IconPlugConnected,
    IconScale,
    IconSend,
    IconShieldLock,
    IconTrash,
    IconX,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Badge,
    Button,
    DataGrid,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Link,
    ProviderLogo,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    useToast,
} from "obp-ui";
import { type FormEvent, type ReactNode, useState } from "react";
import { api, succeed, unwrap } from "~/api/client";
import type { ModelRow, VersionInfo } from "~/api/client";
import {
    INSIDE_NETWORK,
    PROVIDER_LABELS,
    type ReferenceModelInfo,
    type ReferencePlan,
    type ReferenceProvider,
    type ReferenceRunInfo,
    insideAll,
    isRunning,
    referenceKeys,
    useReferenceModels,
    useReferenceRuns,
} from "~/api/referenceQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { SectionError } from "~/components/ErrorState";
import { FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, PanelSection, errorMessage } from "~/components/Section";
import { When } from "~/components/When";
import { useCan } from "~/lib/access";
import { count, percent, points } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { listPrice, listPrices, runCost } from "~/lib/references";
import { SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { ConfirmAction, type Confirmation } from "~/pages/models/dialogs";
import { scoredVersions } from "./scores";

const SETTINGS_PATH = SETTINGS_PATHS.referenceModels;
const POLICY_PATH = settingsHref(SETTINGS_PATHS.referenceModels, "reference-models");
const LOGOS: Partial<Record<ReferenceProvider, "openai" | "anthropic" | "google">> = {
    openai: "openai",
    anthropic: "anthropic",
    google: "google",
};

const STATUS: Record<
    ReferenceRunInfo["status"],
    { label: string; variant: "info" | "success" | "destructive" }
> = {
    scoring: { label: "Scoring", variant: "info" },
    judging: { label: "Judging", variant: "info" },
    ready: { label: "Scored", variant: "success" },
    failed: { label: "Failed", variant: "destructive" },
};

export function ProviderMark({ provider }: { provider: ReferenceProvider }) {
    const logo = LOGOS[provider];
    if (logo) {
        return <ProviderLogo id={logo} className="size-4 shrink-0" />;
    }
    const Mark = provider === "bedrock" ? IconBrandAws : IconPlugConnected;
    return <Mark aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />;
}

function InsideNetwork() {
    return (
        <span className="inline-flex items-center gap-1 text-sm text-success">
            <IconShieldLock aria-hidden="true" className="size-4 shrink-0" />
            {INSIDE_NETWORK}
        </span>
    );
}

export function SentBox({
    inside,
    title,
    children,
}: {
    inside: boolean;
    title: string;
    children: ReactNode;
}) {
    const tone = inside ? "border-success/40 bg-success-soft" : "border-warning/40 bg-warning-soft";
    return (
        <div className={`flex flex-col gap-1 rounded-md border px-3 py-2 ${tone}`}>
            <span className="font-medium">{title}</span>
            {children}
        </div>
    );
}

function host(url: string): string {
    try {
        return new URL(url).host;
    } catch {
        return url;
    }
}

function RunStatus({ run }: { run: ReferenceRunInfo }) {
    const shown = STATUS[run.status];
    const badge = <Badge variant={shown.variant}>{shown.label}</Badge>;
    if (run.status !== "failed" || !run.error) {
        return badge;
    }
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="inline-flex">{badge}</span>
            </TooltipTrigger>
            <TooltipContent className="max-w-sm">{run.error}</TooltipContent>
        </Tooltip>
    );
}

function columns(latest: VersionInfo | undefined): ColumnDef<ReferenceRunInfo, unknown>[] {
    return [
        {
            id: "reference",
            header: "Reference model",
            meta: {
                description:
                    "The provider's model that answered, with the model ID sent to its API.",
            },
            enableHiding: false,
            accessorFn: (run) => run.name.toLowerCase(),
            cell: ({ row }) => (
                <span className="flex min-w-0 items-center gap-2">
                    <ProviderMark provider={row.original.provider} />
                    <span className="flex min-w-0 flex-col">
                        <span className="truncate font-semibold">{row.original.name}</span>
                        <span className="truncate font-mono text-sm text-muted-foreground">
                            {row.original.provider_model}
                        </span>
                        {row.original.inside_network && <InsideNetwork />}
                    </span>
                </span>
            ),
        },
        {
            id: "status",
            header: "Status",
            meta: {
                description: "Queued, running, ready or failed; it opens the job that ran it.",
            },
            accessorFn: (run) => run.status,
            cell: ({ row }) =>
                row.original.job_id ? (
                    <Link href={jobPageHref(row.original.job_id)} className="inline-flex">
                        <RunStatus run={row.original} />
                    </Link>
                ) : (
                    <RunStatus run={row.original} />
                ),
        },
        {
            id: "score",
            header: "Held-out score",
            meta: {
                description:
                    "Its main metric on the rows v0 was scored on, with v0's prompt, graded as a version is.",
            },
            accessorFn: (run) => run.score ?? undefined,
            sortUndefined: "last",
            cell: ({ row }) => <span className="tabular-nums">{percent(row.original.score)}</span>,
        },
        {
            id: "against",
            header: latest ? `v${latest.number} against it` : "Against",
            meta: {
                description:
                    "How far your latest scored version is from it, in points of the main metric.",
            },
            accessorFn: (run) =>
                latest?.score !== null && latest?.score !== undefined && run.score !== null
                    ? latest.score - run.score
                    : undefined,
            sortUndefined: "last",
            cell: ({ row }) => {
                const run = row.original;
                if (!latest || latest.score === null || run.score === null) {
                    return <span className="text-muted-foreground">–</span>;
                }
                const delta = latest.score - run.score;
                const tone = delta >= 0 ? "text-success" : "text-destructive";
                return <span className={`tabular-nums ${tone}`}>{points(delta)}</span>;
            },
        },
        {
            id: "price",
            header: "Cost / 1M tokens",
            meta: {
                description: "List price per 1M tokens, prompt and output, on this run's mix.",
            },
            accessorFn: (run) => run.cost?.per_1m ?? undefined,
            sortUndefined: "last",
            cell: ({ row }) => <span className="tabular-nums">{listPrice(row.original.cost)}</span>,
        },
        {
            id: "run",
            header: "This run",
            meta: { description: "What this run cost at list price, and how many rows failed." },
            accessorFn: (run) => run.cost?.total ?? undefined,
            sortUndefined: "last",
            cell: ({ row }) => (
                <span className="tabular-nums">
                    {runCost(row.original.cost)}
                    {row.original.failed_rows > 0 && (
                        <span className="text-muted-foreground">{` · ${count(row.original.failed_rows)} rows failed`}</span>
                    )}
                </span>
            ),
        },
        {
            id: "scored",
            header: "Scored",
            meta: { description: "When it ran, and how many of v0's scoring rows it was sent." },
            accessorFn: (run) => run.created_at,
            cell: ({ row }) => (
                <span className="block max-w-56 truncate">
                    <When value={row.original.created_at} />
                    {` · ${count(row.original.rows)} rows of v${row.original.baseline}`}
                </span>
            ),
        },
    ];
}

function sentTo(chosen: ReferenceModelInfo[]): string {
    return chosen
        .map((item) => `${PROVIDER_LABELS[item.provider]} at ${host(item.base_url)}`)
        .join(", ");
}

function sentTitle(chosen: ReferenceModelInfo[]): string {
    if (chosen.length === 0) {
        return "These rows leave this install for the provider you pick";
    }
    const inside = chosen.filter((item) => item.inside_network);
    const outside = chosen.filter((item) => !item.inside_network);
    if (outside.length === 0) {
        return `These rows go to ${sentTo(inside)} and stay inside your network`;
    }
    const staying =
        inside.length > 0 ? `; for ${sentTo(inside)} they stay inside your network` : "";
    return `These rows leave this install for ${sentTo(outside)}${staying}`;
}

function WhatIsSent({ plan, chosen }: { plan: ReferencePlan; chosen: ReferenceModelInfo[] }) {
    const rows = `${count(plan.rows)} rows (${count(plan.test_rows)} test set, ${count(plan.held_out_rows)} held out)`;
    const examples =
        plan.examples > 0 ? ` and ${count(plan.examples)} few-shot examples with every row` : "";
    const data = plan.dataset_version_number ? ` of dataset v${plan.dataset_version_number}` : "";
    const inside = insideAll(chosen);
    const terms = inside ? "" : " The provider's own terms apply to them.";
    return (
        <SentBox inside={inside} title={sentTitle(chosen)}>
            <span className="text-sm text-muted-foreground">
                {`${rows}${data}, with v${plan.baseline}'s instructions${examples}.${terms} Every run is recorded in the audit log.`}
            </span>
        </SentBox>
    );
}

function ReferenceChoice({
    reference,
    currency,
    checked,
    onChange,
}: {
    reference: ReferenceModelInfo;
    currency: string;
    checked: boolean;
    onChange: (checked: boolean) => void;
}) {
    const prices = `${PROVIDER_LABELS[reference.provider]} · ${reference.model}`;
    return (
        <FormRow
            id={`reference-${reference.id}`}
            label={reference.name}
            detail={reference.problem ?? prices}
            check={{ checked, onCheckedChange: onChange }}
        >
            <span className="flex items-center gap-2 text-sm text-muted-foreground tabular-nums">
                <ProviderMark provider={reference.provider} />
                {listPrices(reference.input_price, reference.output_price, currency)}
            </span>
        </FormRow>
    );
}

function ScoreDialog({
    slug,
    plan,
    open,
    onOpenChange,
}: {
    slug: string;
    plan: ReferencePlan;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const can = useCan();
    const toast = useToast();
    const client = useQueryClient();
    const references = useReferenceModels(open);
    const [picked, setPicked] = useState<number[]>([]);
    const usable = (references.data?.models ?? []).filter((item) => item.key_set && !item.problem);
    const chosen = usable.filter((item) => picked.includes(item.id));
    const start = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/reference-runs", {
                    params: { path: { name: slug } },
                    body: { reference_model_ids: chosen.map((item) => item.id) },
                }),
            ),
        onSuccess: async (runs) => {
            await client.invalidateQueries({ queryKey: referenceKeys.runs(slug) });
            await client.invalidateQueries({ queryKey: ["jobs"] });
            close();
            toast({
                title:
                    runs.length === 1
                        ? `Scoring ${runs[0].name}`
                        : `Scoring ${runs.length} reference models`,
                description: "Its score appears beside the versions when the job ends.",
                tone: "success",
            });
        },
    });
    const close = () => {
        onOpenChange(false);
        setPicked([]);
        start.reset();
    };
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (chosen.length > 0) {
            start.mutate();
        }
    };
    const none = references.data && usable.length === 0;
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                    <DialogHeader>
                        <DialogTitle>Score reference models</DialogTitle>
                        <DialogDescription>
                            {`They answer the rows v${plan.baseline} was scored on, with the same instructions and answer format, through the same graders. Their scores sit beside the versions; they are never deployed and never the deploy rule's baseline.`}
                        </DialogDescription>
                    </DialogHeader>
                    {references.error && (
                        <SectionError error={references.error} retry={references.refetch} />
                    )}
                    {none ? (
                        <p className="text-muted-foreground">
                            {"No reference model is ready. "}
                            {can.admin ? (
                                <Link href={SETTINGS_PATH} className="text-primary hover:underline">
                                    Add one in Settings
                                </Link>
                            ) : (
                                "An admin adds them under Settings › Reference models."
                            )}
                        </p>
                    ) : (
                        <FormRows>
                            {usable.map((reference) => (
                                <ReferenceChoice
                                    key={reference.id}
                                    reference={reference}
                                    currency={references.data?.currency ?? "USD"}
                                    checked={picked.includes(reference.id)}
                                    onChange={(checked) =>
                                        setPicked((current) =>
                                            checked
                                                ? [...current, reference.id]
                                                : current.filter((id) => id !== reference.id),
                                        )
                                    }
                                />
                            ))}
                        </FormRows>
                    )}
                    <WhatIsSent plan={plan} chosen={chosen} />
                    <ErrorLine error={start.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={chosen.length === 0}
                            loading={start.isPending}
                        >
                            <IconSend aria-hidden="true" />
                            {`Send ${count(plan.rows)} rows and score`}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

function OffLine({ refusal }: { refusal: string }) {
    const can = useCan();
    return (
        <p className="text-muted-foreground">
            {`${refusal}. `}
            {can.admin && (
                <Link href={POLICY_PATH} className="text-primary hover:underline">
                    Open reference model settings
                </Link>
            )}
        </p>
    );
}

export function ReferencesPanel({ row, versions }: { row: ModelRow; versions: VersionInfo[] }) {
    const can = useCan();
    const toast = useToast();
    const client = useQueryClient();
    const found = useReferenceRuns(row.key);
    const [scoring, setScoring] = useState(false);
    const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
    const data = found.data;
    const latest = scoredVersions(versions).at(-1);
    const remove = useMutation({
        mutationFn: (run: ReferenceRunInfo) =>
            succeed(
                api.DELETE("/api/models/{name}/reference-runs/{run_id}", {
                    params: { path: { name: row.key, run_id: run.id } },
                }),
            ),
        onSuccess: () => client.invalidateQueries({ queryKey: referenceKeys.runs(row.key) }),
    });
    const ask = (run: ReferenceRunInfo) =>
        setConfirmation({
            title: `Remove the score of ${run.name}?`,
            description: (
                <p>Its answers and score go. The audit log keeps the record of the run.</p>
            ),
            confirmLabel: "Remove",
            destructive: true,
            run: () =>
                remove.mutateAsync(run).then(
                    () => toast({ title: "Score removed", tone: "success" }),
                    (error) =>
                        toast({
                            title: "Not removed",
                            description: errorMessage(error),
                            tone: "destructive",
                        }),
                ),
        });
    const blocked = data ? (data.refusal ?? data.plan_refusal) : "Loading";
    const empty = Boolean(data) && (data?.runs.length ?? 0) === 0;
    const label = (
        <>
            <IconScale aria-hidden="true" />
            Score reference models
        </>
    );
    return (
        <PanelSection
            icon={IconScale}
            anchor="reference-models"
            title="Reference models"
            tip="Models from OpenAI, Anthropic, Google, Amazon Bedrock or another API, scored on the same held-out rows with the same instructions and graders. They sit beside the versions and are never deployed."
            description={
                data?.runs.length
                    ? "Their scores are dashed lines on the chart above; cost is at the list price an admin set."
                    : undefined
            }
            actions={
                can.build &&
                (blocked || !data?.plan ? (
                    <BlockedButton reason={blocked ?? "No held-out rows yet"} variant="outline">
                        {label}
                    </BlockedButton>
                ) : (
                    <Button variant="outline" onClick={() => setScoring(true)}>
                        {label}
                    </Button>
                ))
            }
            bare
        >
            {data && !data.allowed && (
                <OffLine refusal={data.refusal ?? "Reference models are off"} />
            )}
            {data?.allowed && empty && !found.error && (
                <p className="text-muted-foreground">
                    No reference model scored yet. Score one to see how far your own model is from
                    it, and at what cost.
                </p>
            )}
            {!empty || found.error ? (
                <DataGrid
                    columns={columns(latest)}
                    rows={data?.runs ?? []}
                    loading={found.isLoading}
                    loadingLabel="Loading reference models"
                    getRowId={(run) => String(run.id)}
                    rowLabel={(run) => `Reference model ${run.name}`}
                    rowActions={
                        can.build
                            ? (run) =>
                                  isRunning(run) ? (
                                      <BlockedButton
                                          reason="It is still being scored: cancel its job first."
                                          variant="ghost"
                                          size="icon"
                                          label={`Remove the score of ${run.name}`}
                                      >
                                          <IconTrash aria-hidden="true" />
                                      </BlockedButton>
                                  ) : (
                                      <Tooltip>
                                          <TooltipTrigger asChild>
                                              <Button
                                                  variant="ghost"
                                                  size="icon"
                                                  aria-label={`Remove the score of ${run.name}`}
                                                  onClick={() => ask(run)}
                                              >
                                                  <IconTrash aria-hidden="true" />
                                              </Button>
                                          </TooltipTrigger>
                                          <TooltipContent>Remove</TooltipContent>
                                      </Tooltip>
                                  )
                            : undefined
                    }
                    empty={
                        found.error ? (
                            <SectionError error={found.error} retry={found.refetch} />
                        ) : (
                            "No reference model scored yet. Score one to see how far your own model is from it, and at what cost."
                        )
                    }
                />
            ) : null}
            {data?.plan && (
                <ScoreDialog
                    slug={row.key}
                    plan={data.plan}
                    open={scoring}
                    onOpenChange={setScoring}
                />
            )}
            <ConfirmAction
                confirmation={confirmation}
                onOpenChange={(open) => !open && setConfirmation(null)}
            />
        </PanelSection>
    );
}
