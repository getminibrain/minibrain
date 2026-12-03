import { IconActivityHeartbeat, IconBug, IconFlask, IconSend } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Link,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    cn,
    useToast,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type FailureExample,
    type FailureModeInfo,
    type LiveScoresReport,
    type LiveScoringInfo,
    type ModelDetail,
    type ModelRow,
    api,
    unwrap,
} from "~/api/client";
import { useModel } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { PanelSection, errorMessage } from "~/components/Section";
import { Sparkline } from "~/components/Sparkline";
import { LineChart, SERIES_COLORS } from "~/components/charts/LineChart";
import { axisShare } from "~/components/charts/axis";
import { useCan } from "~/lib/access";
import { count, percent, points } from "~/lib/format";
import { metricName } from "~/lib/metrics";
import { REQUEST_BODIES_ID, deploymentPageHref, modelPageHref } from "~/lib/modelLinks";
import { exactTime } from "~/lib/time";
import { AddExampleDialog } from "./evaluation/addExample";

const DAYS = 30;
const REFRESH_MS = 30000;
const OFF = "off";
const SHARES = [0.01, 0.05, 0.1, 0.25, 1];

const liveKeys = {
    scoring: (slug: string) => ["model", slug, "live-scoring"] as const,
    scores: (slug: string) => ["model", slug, "live-scores"] as const,
    modes: (slug: string) => ["model", slug, "failure-modes"] as const,
};

function path(slug: string) {
    return { params: { path: { name: slug } } };
}

function useLiveScoring(slug: string) {
    return useQuery({
        queryKey: liveKeys.scoring(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/live-scoring", path(slug))),
    });
}

function useLiveScores(slug: string, enabled: boolean) {
    return useQuery({
        queryKey: liveKeys.scores(slug),
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/live-scores", {
                    params: { path: { name: slug }, query: { days: DAYS } },
                }),
            ),
        refetchInterval: REFRESH_MS,
        enabled,
    });
}

function useFailureModes(slug: string, enabled: boolean) {
    return useQuery({
        queryKey: liveKeys.modes(slug),
        queryFn: () => unwrap(api.GET("/api/models/{name}/failure-modes", path(slug))),
        refetchInterval: REFRESH_MS,
        enabled,
    });
}

function shareText(share: number): string {
    return `${Math.round(share * 100)}% of answers`;
}

function ShareControl({ slug, info }: { slug: string; info: LiveScoringInfo }) {
    const client = useQueryClient();
    const toast = useToast();
    const save = useMutation({
        mutationFn: (choice: string) =>
            unwrap(
                api.PUT("/api/models/{name}/live-scoring", {
                    ...path(slug),
                    body:
                        choice === OFF
                            ? { enabled: false, share: info.share }
                            : { enabled: true, share: Number(choice) },
                }),
            ),
        onSuccess: (saved) => {
            client.setQueryData(liveKeys.scoring(slug), saved);
            return client.invalidateQueries({ queryKey: ["model", slug] });
        },
        onError: (error) =>
            toast({ title: "Not changed", description: errorMessage(error), tone: "destructive" }),
    });
    const value = info.enabled ? String(info.share) : OFF;
    const choices = SHARES.includes(info.share) ? SHARES : [...SHARES, info.share].sort();
    return (
        <Select value={value} onValueChange={(next) => save.mutate(String(next ?? value))}>
            <SelectTrigger
                aria-label="Live answers scored"
                className="w-48"
                disabled={save.isPending}
            >
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                <SelectItem value={OFF}>Live scoring off</SelectItem>
                {choices.map((share) => (
                    <SelectItem key={share} value={String(share)}>
                        {`Score ${shareText(share)}`}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function Figure({
    label,
    value,
    note,
    alert = false,
}: { label: string; value: ReactNode; note?: ReactNode; alert?: boolean }) {
    return (
        <div className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd
                className={cn(
                    "text-xl tabular-nums",
                    alert ? "text-destructive" : "text-foreground",
                )}
            >
                {value}
            </dd>
            <dd className="text-sm text-muted-foreground tabular-nums">{note ?? " "}</dd>
        </div>
    );
}

function dayLabel(value: number): string {
    return new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function LiveChart({ row, report }: { row: ModelRow; report: LiveScoresReport }) {
    const rows = report.days.map((day) => ({
        step: Date.parse(day.at),
        live: day.score ?? null,
    }));
    const empty = report.days.every((day) => day.scored === 0);
    return (
        <LineChart
            rows={rows}
            series={[{ key: "live", label: "Live score", color: SERIES_COLORS[0], dots: true }]}
            format={percent}
            axisFormat={axisShare}
            label={`Live score of ${row.name} by day`}
            height={200}
            yDomain={[0, 1]}
            levels={
                report.held_out
                    ? [
                          {
                              at: report.held_out.score,
                              label: `Held out v${report.held_out.version} ${percent(report.held_out.score)}`,
                          },
                      ]
                    : []
            }
            legend={false}
            xFormat={dayLabel}
            readoutTitle={dayLabel}
            empty={
                empty
                    ? {
                          title: "No live answers scored yet",
                          hint: "Scores show here a few minutes after sampled answers come in.",
                      }
                    : null
            }
        />
    );
}

function Summary({ report }: { report: LiveScoresReport }) {
    const gap = report.gap;
    return (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 lg:grid-cols-4">
            <Figure
                label="Live, last 7 days"
                value={percent(report.recent)}
                note={`${count(report.recent_scored)} answers scored`}
            />
            <Figure
                label={report.held_out ? `Held out, v${report.held_out.version}` : "Held out"}
                value={percent(report.held_out?.score)}
                note={metricName(report.metric)}
            />
            <Figure
                label="Gap"
                value={gap === null || gap === undefined ? "–" : `${points(-gap)} pts`}
                alert={report.gap_warning}
                note={report.gap_warning ? "Live is well below held out" : "Live against held out"}
            />
            <Figure label="Waiting" value={count(report.waiting)} note="Sampled, not scored yet" />
        </dl>
    );
}

function Blocked({ row, info }: { row: ModelRow; info: LiveScoringInfo }) {
    if (info.blocked === "content") {
        return (
            <p className="text-muted-foreground">
                {"Live scoring reads kept inputs and answers, and this model does not keep them · "}
                <Link
                    href={`${deploymentPageHref(row.key)}#${REQUEST_BODIES_ID}`}
                    className="text-primary hover:underline"
                >
                    Change in Settings
                </Link>
            </p>
        );
    }
    if (info.blocked === "graders") {
        return (
            <p className="text-muted-foreground">
                {"No grader of the live version works without an expected answer · "}
                <Link
                    href={`${modelPageHref(row.key, "evaluation")}#scoring`}
                    className="text-primary hover:underline"
                >
                    Add a judge in Evaluation
                </Link>
            </p>
        );
    }
    return (
        <p className="text-muted-foreground">
            Off. When on, a share of live answers is scored in the background by the graders that
            need no expected answer: the judge, JSON valid, or in the label set.
        </p>
    );
}

export function LiveScoreSection({ row }: { row: ModelRow }) {
    const can = useCan();
    const scoring = useLiveScoring(row.key);
    const info = scoring.data;
    const scores = useLiveScores(row.key, Boolean(info?.enabled));
    return (
        <PanelSection
            icon={IconActivityHeartbeat}
            anchor="live-score"
            title="Live score"
            tip={`A share of live answers, at most ${count(info?.hourly ?? 200)} an hour, scored by the live version's graders that need no expected answer, as background jobs, never on the request path. The line marks the live version's held-out score on the same metric.`}
            actions={can.build && info ? <ShareControl slug={row.key} info={info} /> : undefined}
        >
            {scoring.error ? (
                <SectionError error={scoring.error} retry={scoring.refetch} />
            ) : !info ? null : info.blocked !== "none" && !scores.data ? (
                <Blocked row={row} info={info} />
            ) : (
                <div className="flex flex-col gap-6">
                    {info.blocked !== "none" && <Blocked row={row} info={info} />}
                    {scores.data && <Summary report={scores.data} />}
                    {scores.data && <LiveChart row={row} report={scores.data} />}
                    {scores.error && <SectionError error={scores.error} retry={scores.refetch} />}
                </div>
            )}
        </PanelSection>
    );
}

function trendPoints(mode: FailureModeInfo) {
    return mode.trend.map((value, index) => ({
        key: String(index),
        label: `${mode.trend.length - 1 - index} days ago`,
        value,
    }));
}

function useSendToReview(slug: string) {
    const client = useQueryClient();
    const toast = useToast();
    return useMutation({
        mutationFn: (mode: number) =>
            unwrap(
                api.POST("/api/models/{name}/failure-modes/{mode_id}/review", {
                    params: { path: { name: slug, mode_id: mode } },
                }),
            ),
        onSuccess: (result) => {
            toast({
                title:
                    result.sent === 1
                        ? "1 answer sent to review"
                        : `${count(result.sent)} answers sent to review`,
                description: result.skipped
                    ? `${count(result.skipped)} were already in review.`
                    : undefined,
                tone: "success",
            });
            return client.invalidateQueries({ queryKey: liveKeys.modes(slug) });
        },
        onError: (error) =>
            toast({ title: "Not sent", description: errorMessage(error), tone: "destructive" }),
    });
}

function ExampleRow({
    example,
    onSave,
}: {
    example: FailureExample;
    onSave: (example: FailureExample) => void;
}) {
    return (
        <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-4 border-t py-3 first:border-t-0">
            <div className="flex min-w-0 flex-col gap-1">
                <span className="text-sm text-muted-foreground">
                    {`Input · v${example.version ?? "–"} · ${exactTime(example.at)}`}
                </span>
                <p className="line-clamp-4 break-words whitespace-pre-wrap">{example.input}</p>
            </div>
            <div className="flex min-w-0 flex-col gap-1">
                <span className="flex items-center justify-between gap-2 text-sm text-muted-foreground">
                    <span>{`Answer · scored ${percent(example.score)}`}</span>
                    {example.in_review ? (
                        <Badge variant="neutral">In review</Badge>
                    ) : (
                        <Button variant="ghost" size="sm" onClick={() => onSave(example)}>
                            <IconFlask />
                            Save as test example
                        </Button>
                    )}
                </span>
                <p className="line-clamp-4 break-words whitespace-pre-wrap">{example.output}</p>
                {example.reason && (
                    <p className="text-sm text-muted-foreground">{example.reason}</p>
                )}
            </div>
        </div>
    );
}

function ModeDialog({
    row,
    mode,
    detail,
    onClose,
}: {
    row: ModelRow;
    mode: FailureModeInfo | null;
    detail: ModelDetail | undefined;
    onClose: () => void;
}) {
    const send = useSendToReview(row.key);
    const [saving, setSaving] = useState<FailureExample | null>(null);
    const waiting = mode?.examples.filter((item) => !item.in_review).length ?? 0;
    return (
        <>
            <Dialog
                open={mode !== null && saving === null}
                onOpenChange={(open) => !open && onClose()}
            >
                <DialogContent className="sm:max-w-3xl">
                    <DialogHeader>
                        <DialogTitle>{mode?.name ?? "Failure mode"}</DialogTitle>
                        <DialogDescription>
                            {mode
                                ? `${count(mode.count)} low-scoring answers in the last 30 days. The newest are below; send them to the review queue, where an accepted answer becomes a training row, or save one as a test example.`
                                : ""}
                        </DialogDescription>
                    </DialogHeader>
                    <div className="max-h-[28rem] overflow-y-auto">
                        {mode?.examples.map((example) => (
                            <ExampleRow
                                key={example.request_id}
                                example={example}
                                onSave={setSaving}
                            />
                        ))}
                    </div>
                    <DialogFooter>
                        <Button variant="outline" onClick={onClose}>
                            Close
                        </Button>
                        <Button
                            disabled={!mode || waiting === 0}
                            loading={send.isPending}
                            onClick={() => mode && send.mutate(mode.id)}
                        >
                            <IconSend />
                            Send to review
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
            {detail && saving && (
                <AddExampleDialog
                    key={saving.request_id}
                    detail={detail}
                    open
                    onOpenChange={(open) => !open && setSaving(null)}
                    found={{
                        input: saving.input,
                        output: saving.output,
                        version: saving.version ?? null,
                        response_id: saving.response_id ?? null,
                    }}
                />
            )}
        </>
    );
}

function ModesTable({
    modes,
    content,
    onOpen,
}: {
    modes: FailureModeInfo[];
    content: boolean;
    onOpen: (mode: FailureModeInfo) => void;
}) {
    return (
        <Table aria-label="Failure modes">
            <TableHeader>
                <TableRow>
                    <TableHead className="pl-panel">Failure mode</TableHead>
                    <TableHead>Named by</TableHead>
                    <TableHead className="text-right">Answers</TableHead>
                    <TableHead>Last 14 days</TableHead>
                    <TableHead className="pr-panel text-right">Last seen</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {modes.map((mode, index) => (
                    <TableRow key={mode.id}>
                        <TableCell className="pl-panel">
                            {content && mode.name ? (
                                <button
                                    type="button"
                                    className="text-left font-medium text-primary hover:underline"
                                    onClick={() => onOpen(mode)}
                                >
                                    {mode.name}
                                </button>
                            ) : (
                                <span className="text-muted-foreground">{`Failure mode ${index + 1}`}</span>
                            )}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                            {mode.named_by === "judge" ? "Judge" : "Most common words"}
                        </TableCell>
                        <TableCell className="text-right">{count(mode.count)}</TableCell>
                        <TableCell>
                            <Sparkline
                                points={trendPoints(mode)}
                                width={112}
                                height={24}
                                label={`Low-scoring answers per day for ${mode.name ?? `failure mode ${index + 1}`}`}
                                format={(value) => count(value)}
                            />
                        </TableCell>
                        <TableCell className="pr-panel text-right text-muted-foreground">
                            {mode.last_at ? exactTime(mode.last_at) : "–"}
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

export function FailureModesSection({ row }: { row: ModelRow }) {
    const scoring = useLiveScoring(row.key);
    const modes = useFailureModes(row.key, Boolean(scoring.data?.enabled));
    const detail = useModel(row.key);
    const [open, setOpen] = useState<number | null>(null);
    const report = modes.data;
    if (!scoring.data?.enabled) {
        return null;
    }
    const chosen = report?.modes.find((mode) => mode.id === open) ?? null;
    return (
        <PanelSection
            icon={IconBug}
            anchor="failure-modes"
            title="Failure modes"
            tip="Live answers that scored below 50% in the last 30 days, grouped by how alike their inputs and reasons are. A group is named by the judge when the model has one, otherwise by its most common words."
            description={
                report && !report.content
                    ? "Names and examples come from kept inputs and answers, so they need the Builder role."
                    : report && report.ungrouped > 0
                      ? `${count(report.ungrouped)} of ${count(report.low)} low-scoring answers are in no group yet.`
                      : undefined
            }
            flush
        >
            {modes.error ? (
                <div className="p-panel">
                    <SectionError error={modes.error} retry={modes.refetch} />
                </div>
            ) : !report ? null : report.modes.length === 0 ? (
                <p className="p-panel text-muted-foreground">
                    {report.low === 0
                        ? "No low-scoring live answers in the last 30 days."
                        : "No two low-scoring answers are alike enough to group yet."}
                </p>
            ) : (
                <ModesTable
                    modes={report.modes}
                    content={report.content}
                    onOpen={(mode) => setOpen(mode.id)}
                />
            )}
            <ModeDialog
                row={row}
                mode={chosen}
                detail={detail.data}
                onClose={() => setOpen(null)}
            />
        </PanelSection>
    );
}
