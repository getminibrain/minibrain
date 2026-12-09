import { IconGauge, IconGitCompare, IconPencil } from "@tabler/icons-react";
import { Button, Link, StatusDot, Tooltip, TooltipContent, TooltipTrigger, cn } from "obp-ui";
import type { RuleCheck, VersionInfo } from "~/api/client";
import { PanelSection } from "~/components/Section";
import { useCan } from "~/lib/access";
import { count, percent } from "~/lib/format";
import { metricName } from "~/lib/metrics";
import { evaluationHref, modelCompareHref } from "~/lib/modelLinks";
import { AnswerRows, Breakdown, compareBlocked } from "./versionChanges";
import { NoiseNote, ScoreTable } from "./versionScore";
import { type Peers, type Phase, UNSCORED, referenceOf } from "./versionState";

const SIGNS: Record<string, string> = { ">=": "≥", "<=": "≤", "==": "=", ">": ">", "<": "<" };

function CompareButton({
    slug,
    version,
    phase,
    peers,
}: { slug: string; version: VersionInfo; phase: Phase; peers: Peers }) {
    const can = useCan();
    const reference = referenceOf(peers);
    if (!reference || compareBlocked(version, phase, peers, can.build)) {
        return (
            <Button variant="outline" disabled>
                <IconGitCompare />
                Compare
            </Button>
        );
    }
    const other = reference.version.number;
    return (
        <Button variant="outline" asChild>
            <Link
                href={modelCompareHref(
                    slug,
                    Math.min(other, version.number),
                    Math.max(other, version.number),
                )}
            >
                <IconGitCompare />
                {`Compare with ${reference.label}`}
            </Link>
        </Button>
    );
}

function shareText(value: number | null | undefined): string {
    if (value === null || value === undefined) {
        return "–";
    }
    return value <= 1 ? percent(value) : value.toLocaleString();
}

function sentence(text: string): string {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
}

function checkName(check: RuleCheck): string {
    if (check.live !== null && check.live !== undefined) {
        return `Beats live v${check.live}`;
    }
    if (check.metric && check.op && check.target !== null && check.target !== undefined) {
        if (check.name.startsWith("meets") || check.name.startsWith("general")) {
            return sentence(check.name);
        }
        return `${metricName(check.metric)} ${SIGNS[check.op] ?? check.op} ${shareText(check.target)}`;
    }
    return sentence(check.name);
}

function checkValue(check: RuleCheck): string {
    if (check.actual === null || check.actual === undefined) {
        return check.detail;
    }
    if (check.live !== null && check.live !== undefined) {
        return `${shareText(check.actual)} vs ${shareText(check.target)}`;
    }
    return shareText(check.actual);
}

function CheckLine({ check }: { check: RuleCheck }) {
    const value = checkValue(check);
    return (
        <li className="grid h-9 grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-panel">
            <span className="flex min-w-0 items-center gap-2">
                <StatusDot tone={check.passed ? "success" : "destructive"} className="shrink-0" />
                <span className="sr-only">{check.passed ? "Met: " : "Not met: "}</span>
                <span className="truncate">{checkName(check)}</span>
            </span>
            <Tooltip>
                <TooltipTrigger asChild>
                    <span
                        className={cn(
                            "max-w-48 cursor-default truncate text-right tabular-nums",
                            !check.passed && "text-destructive",
                        )}
                    >
                        {value}
                    </span>
                </TooltipTrigger>
                <TooltipContent className="max-w-xs whitespace-normal">
                    {sentence(check.detail)}
                </TooltipContent>
            </Tooltip>
        </li>
    );
}

function ruleState(version: VersionInfo, phase: Phase): { text: string; className?: string } {
    const decision = version.promotion;
    if (UNSCORED.includes(phase)) {
        return { text: "Once scored", className: "text-muted-foreground" };
    }
    if (!decision || decision.checks.length === 0) {
        return { text: "No rule", className: "text-muted-foreground" };
    }
    if (!decision.scored) {
        return { text: "Not scored", className: "text-muted-foreground" };
    }
    return decision.passed
        ? { text: "Met", className: "text-success" }
        : { text: "Not met", className: "text-destructive" };
}

function RuleChecks({
    slug,
    version,
    phase,
}: {
    slug: string;
    version: VersionInfo;
    phase: Phase;
}) {
    const can = useCan();
    const checks = version.promotion?.checks ?? [];
    const state = ruleState(version, phase);
    return (
        <div className="flex min-w-0 flex-col">
            <div className="flex h-8 items-center justify-between gap-3 border-b bg-muted px-panel text-sm text-muted-foreground">
                <span className="flex items-center gap-2">
                    Deploy rule
                    <span className={cn("font-medium", state.className)}>{state.text}</span>
                </span>
                {can.build && (
                    <Link
                        href={evaluationHref(slug, "scoring")}
                        className="flex items-center gap-1 text-primary hover:underline"
                    >
                        <IconPencil aria-hidden="true" className="size-4" />
                        Edit
                    </Link>
                )}
            </div>
            {UNSCORED.includes(phase) ? (
                <p className="px-panel py-3 text-muted-foreground">
                    {`Checked once v${version.number} is scored.`}
                </p>
            ) : checks.length === 0 ? (
                <p className="px-panel py-3 text-muted-foreground">
                    Nothing to check: any ready version can go live.
                </p>
            ) : (
                <ul className="flex flex-col divide-y" aria-label="Deploy rule checks">
                    {checks.map((check) => (
                        <CheckLine key={check.name} check={check} />
                    ))}
                </ul>
            )}
        </div>
    );
}

export function EvaluationSection({
    slug,
    version,
    versions,
    phase,
    peers,
}: {
    slug: string;
    version: VersionInfo;
    versions: VersionInfo[];
    phase: Phase;
    peers: Peers;
}) {
    const held = version.held_out?.examples;
    const reference = referenceOf(peers);
    const scored = phase === "ready" && version.score !== null;
    return (
        <PanelSection
            icon={IconGauge}
            title="Evaluation"
            tip={`Measured on ${held ? `${count(held)} ` : ""}held-out rows the version never trained on. Each change is v${version.number} against that column; shares change in points.${reference ? ` Bars mark ${reference.label}.` : ""}`}
            actions={<CompareButton slug={slug} version={version} phase={phase} peers={peers} />}
            flush
        >
            <div className="grid divide-y xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] xl:divide-x xl:divide-y-0">
                <div className="flex min-w-0 flex-col">
                    <ScoreTable version={version} versions={versions} phase={phase} peers={peers} />
                    <div className="flex h-10 items-center border-t px-panel">
                        <NoiseNote version={version} phase={phase} peers={peers} />
                    </div>
                </div>
                <RuleChecks slug={slug} version={version} phase={phase} />
            </div>
            {scored && <Breakdown version={version} reference={reference} />}
            <AnswerRows slug={slug} version={version} phase={phase} peers={peers} />
        </PanelSection>
    );
}
