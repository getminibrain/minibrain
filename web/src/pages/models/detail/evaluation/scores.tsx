import { IconChartLine } from "@tabler/icons-react";
import { Link, StatusDot } from "obp-ui";
import type { ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { type ReferenceRunInfo, useReferenceRuns } from "~/api/referenceQueries";
import { PanelSection } from "~/components/Section";
import { LineChart, type LineMarker, SERIES_COLORS } from "~/components/charts/LineChart";
import { axisNumber } from "~/components/charts/axis";
import { count, percent, pointsSize } from "~/lib/format";
import { targetPercent } from "~/lib/judging";
import { metricName } from "~/lib/metrics";
import { modelDataHref, trainHref } from "~/lib/modelLinks";
import { comparison, scoredRuns } from "~/lib/references";
import { isDeployed } from "../header";
import { liveOf, versionLabel } from "../makeLive";

const HEIGHT = 240;
const SCORE = "score";
const RULE_OPS = new Set([">=", ">"]);

export function scoredVersions(versions: VersionInfo[]): VersionInfo[] {
    return versions
        .filter((version) => version.status === "ready" && version.score !== null)
        .sort((left, right) => left.number - right.number);
}

function axisPercent(value: number, step: number): string {
    return `${axisNumber(value, step)}%`;
}

function readPercent(value: number): string {
    return percent(value / 100);
}

function ruleLevel(detail: ModelDetail | undefined, metric: string | null): LineMarker | null {
    const threshold = detail?.promotion.thresholds?.find(
        (item) => item.metric === metric && RULE_OPS.has(item.op),
    );
    return threshold
        ? { at: threshold.value * 100, label: `Deploy rule ${percent(threshold.value)}` }
        : null;
}

function targetLevel(detail: ModelDetail | undefined): LineMarker | null {
    const target = detail?.promotion.target;
    return target === null || target === undefined
        ? null
        : { at: target * 100, label: `Target ${targetPercent(target)}` };
}

function lowerBound(values: number[]): number {
    const lowest = Math.min(...values);
    return Math.max(0, Math.floor((lowest - 5) / 10) * 10);
}

const SHOWN_REFERENCES = 3;

function referenceLevels(runs: ReferenceRunInfo[], metric: string | null): LineMarker[] {
    const byScore = new Map<string, ReferenceRunInfo[]>();
    for (const run of runs) {
        if (run.main_metric === metric && run.score !== null) {
            const key = percent(run.score);
            byScore.set(key, [...(byScore.get(key) ?? []), run]);
        }
    }
    return [...byScore.entries()].slice(0, SHOWN_REFERENCES).map(([shown, same]) => ({
        at: (same[0].score ?? 0) * 100,
        label: `${same.map((run) => run.name).join(", ")} ${shown}`,
        above: true,
    }));
}

function ruleText(version: VersionInfo): { text: string; tone: string } | null {
    if (!version.promotion?.scored) {
        return null;
    }
    return version.promotion.passed
        ? { text: "meets your deploy rule", tone: "text-success" }
        : { text: "doesn't meet your deploy rule", tone: "text-destructive" };
}

function Headline({
    latest,
    deployed,
    scoring,
}: {
    latest: VersionInfo | undefined;
    deployed: VersionInfo | undefined;
    scoring: VersionInfo | undefined;
}) {
    if (!latest) {
        return (
            <p className="text-muted-foreground">
                {scoring ? `v${scoring.number} is being scored` : "Nothing scored"}
            </p>
        );
    }
    const rule = ruleText(latest);
    const parts = [
        <span key="latest" className="font-medium text-foreground">
            {`v${latest.number} · ${percent(latest.score)}`}
        </span>,
        rule && (
            <span key="rule" className={rule.tone}>
                {rule.text}
            </span>
        ),
        deployed?.number === latest.number ? (
            <span key="deployed">deployed</span>
        ) : deployed ? (
            <span key="deployed">{`deployed v${deployed.number} · ${percent(deployed.score)}`}</span>
        ) : (
            <span key="deployed">not deployed</span>
        ),
    ].filter(Boolean);
    return (
        <p className="flex flex-wrap items-baseline gap-x-2 text-muted-foreground tabular-nums">
            {parts.map((part, index) => (
                <span key={part ? String(part.key) : index} className="flex items-baseline gap-2">
                    {index > 0 && <span aria-hidden="true">·</span>}
                    {part}
                </span>
            ))}
        </p>
    );
}

function scoredOn(version: VersionInfo): string {
    const golden = version.golden_set?.examples ?? 0;
    const total = version.held_out?.examples ?? 0;
    if (golden > 0 && total > golden) {
        return `${count(golden)} golden examples and ${count(total - golden)} held-out rows`;
    }
    return golden > 0 ? `its ${count(golden)} golden examples` : `${count(total)} held-out rows`;
}

export function TargetVerdict({
    row,
    detail,
    versions,
    compact = false,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
    compact?: boolean;
}) {
    const target = detail?.promotion.target;
    if (target === null || target === undefined) {
        return null;
    }
    const trained = versions.some(
        (version) => version.kind !== "prompt" && version.status === "ready",
    );
    if (trained) {
        return null;
    }
    const prompts = scoredVersions(versions).filter((version) => version.kind === "prompt");
    const meeting = prompts.find((version) => version.headline?.no_training_needed);
    const goal = `the ${targetPercent(target)} target`;
    if (meeting) {
        return (
            <p className="flex items-baseline gap-2 tabular-nums">
                <StatusDot tone="success" className="translate-y-[-1px]" />
                <span>
                    <span className="font-medium">No training needed:</span>
                    {` v${meeting.number} scores ${percent(meeting.score)} on ${scoredOn(meeting)}, at or above ${goal}. Deploy it as it is.`}
                </span>
            </p>
        );
    }
    const baseline = prompts.at(-1);
    if (!baseline || baseline.score === null) {
        return null;
    }
    const gap = `${pointsSize(target - baseline.score)} pts short of ${goal}`;
    return (
        <p className="flex items-baseline gap-2 tabular-nums">
            <StatusDot tone="warning" className="translate-y-[-1px]" />
            <span>
                {compact
                    ? "A trained version has to close the gap. "
                    : `v${baseline.number} scores ${percent(baseline.score)} on ${scoredOn(baseline)}, ${gap}: a trained version has to close the gap. `}
                <Link
                    href={detail?.dataset ? trainHref(row.key) : modelDataHref(row.key)}
                    className="whitespace-nowrap text-primary hover:underline"
                >
                    {detail?.dataset ? `Train v${nextNumber(versions)}` : "Add data to train"}
                </Link>
            </span>
        </p>
    );
}

function nextNumber(versions: VersionInfo[]): number {
    return Math.max(-1, ...versions.map((version) => version.number)) + 1;
}

export function ScoresPanel({
    row,
    detail,
    versions,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
}) {
    const scored = scoredVersions(versions);
    const latest = scored.at(-1);
    const deployed = isDeployed(row) ? liveOf(versions) : undefined;
    const metric = latest?.main_metric ?? null;
    const byNumber = new Map(scored.map((version) => [version.number, version]));
    const rows = scored.map((version) => ({
        step: version.number,
        [SCORE]: (version.score ?? 0) * 100,
    }));
    const level = ruleLevel(detail, metric);
    const goal = targetLevel(detail);
    const references = scoredRuns(useReferenceRuns(row.key).data?.runs ?? []);
    const shownReferences = referenceLevels(references, metric);
    const best = references.find((run) => run.main_metric === metric);
    const empty = rows.length === 0;
    const first = scored[0]?.number ?? 0;
    const last = latest?.number ?? 0;
    const values = [
        ...rows.map((item) => item[SCORE]),
        ...(level ? [level.at] : []),
        ...(goal ? [goal.at] : []),
        ...shownReferences.map((item) => item.at),
    ];
    const deployedScored = deployed && byNumber.has(deployed.number) ? deployed : undefined;
    return (
        <PanelSection
            icon={IconChartLine}
            anchor="scores"
            title="Scores"
            tip={`${metricName(metric)} of each ready version on the held-out rows it never trained on. A hollow dot doesn't meet your deploy rule; a dashed line with a name is a reference model.`}
        >
            <div className="flex flex-col gap-3">
                <Headline
                    latest={latest}
                    deployed={deployed}
                    scoring={versions.find((version) => version.status === "evaluating")}
                />
                {latest?.headline ? (
                    <p className="font-medium tabular-nums">{latest.headline.text}</p>
                ) : (
                    latest &&
                    best && (
                        <p className="text-muted-foreground tabular-nums">
                            {comparison(latest, best)}
                        </p>
                    )
                )}
                <TargetVerdict row={row} detail={detail} versions={versions} compact />
                <LineChart
                    rows={rows}
                    series={[
                        {
                            key: SCORE,
                            label: metricName(metric),
                            color: SERIES_COLORS[0],
                            dots: true,
                            hollow: (value) => byNumber.get(value)?.promotion?.passed === false,
                        },
                    ]}
                    format={readPercent}
                    axisFormat={axisPercent}
                    label={`${metricName(metric)} by version for ${row.name}`}
                    height={HEIGHT}
                    legend={false}
                    domain={first === last ? [first - 1, last + 1] : [first, last]}
                    yDomain={empty ? [0, 100] : [lowerBound(values), 100]}
                    xFormat={(value) => (byNumber.has(value) ? `v${value}` : "")}
                    readoutTitle={(value) => {
                        const version = byNumber.get(value);
                        return version ? versionLabel(version) : `v${value}`;
                    }}
                    readoutNotes={(value) => {
                        const version = byNumber.get(value);
                        const rule = version ? ruleText(version) : null;
                        return [
                            ...(rule
                                ? [`${rule.text.charAt(0).toUpperCase()}${rule.text.slice(1)}`]
                                : []),
                            ...(deployed?.number === value ? ["Deployed"] : []),
                        ];
                    }}
                    markers={
                        deployedScored
                            ? [{ at: deployedScored.number, label: "Deployed" }]
                            : undefined
                    }
                    levels={
                        empty
                            ? undefined
                            : [
                                  ...(goal ? [goal] : []),
                                  ...(level ? [level] : []),
                                  ...shownReferences,
                              ]
                    }
                    empty={empty ? { title: "No scores yet" } : null}
                />
            </div>
        </PanelSection>
    );
}
