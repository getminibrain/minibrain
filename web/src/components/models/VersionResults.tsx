import { Badge } from "obp-ui";
import type { ComponentType } from "react";
import type { VersionInfo } from "~/api/client";
import { percent } from "~/lib/format";
import { checkSentence } from "~/lib/judging";
import { metricName } from "~/lib/metrics";
import { AnswerResults } from "./results/answer";
import { ClassifyResults } from "./results/classify";
import { ExtractResults } from "./results/extract";
import { FreeTextResults } from "./results/freeText";
import type { Split, ViewProps } from "./results/parts";
import { RewriteResults } from "./results/rewrite";
import { SqlResults } from "./results/sql";

type Decision = NonNullable<VersionInfo["promotion"]>;

export function GraderScores({ split, main }: { split: Split; main: string | null | undefined }) {
    const others = split.scores.filter((item) => item.metric !== main);
    if (others.length === 0) {
        return null;
    }
    return (
        <div className="flex flex-wrap gap-x-8 gap-y-2">
            {others.map((item) => (
                <div key={`${item.grader}:${item.metric}`} className="min-w-24">
                    <div className="text-sm text-muted-foreground">{metricName(item.metric)}</div>
                    <div className="text-base font-semibold tabular-nums">
                        {item.metric === "macro_f1" ? item.value.toFixed(3) : percent(item.value)}
                    </div>
                </div>
            ))}
        </div>
    );
}

export function ScoredBy({ version }: { version: VersionInfo }) {
    const graders = [
        ...new Set(
            (version.held_out?.scores ?? []).map(
                (item) => `${metricName(item.grader).toLowerCase()} v${item.version}`,
            ),
        ),
    ];
    if (graders.length === 0) {
        return null;
    }
    return <p className="text-sm text-muted-foreground">{`Scored by ${graders.join(", ")}`}</p>;
}

function UnscoredDecision({ decision }: { decision: Decision }) {
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold">Can it go live?</h3>
                <Badge variant="neutral">Not scored</Badge>
            </div>
            <p className="text-muted-foreground">
                {decision.passed
                    ? "Nothing measures this version yet. The deploy rule asks for no score, so it can go live as it is."
                    : "Nothing measures this version yet, and the deploy rule needs a score. Add test examples or pick a dataset to score it."}
            </p>
        </div>
    );
}

export function PromotionDecision({ decision }: { decision: Decision }) {
    if (!decision.scored) {
        return <UnscoredDecision decision={decision} />;
    }
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex items-center gap-2">
                <h3 className="text-base font-semibold">Can it go live?</h3>
                <Badge variant={decision.passed ? "success" : "warning"}>
                    {decision.passed ? "Yes" : "Not yet"}
                </Badge>
            </div>
            {decision.checks.length === 0 ? (
                <p className="text-muted-foreground">
                    The deploy rule asks for nothing, so any ready version can go live.
                </p>
            ) : (
                <ul className="flex flex-col gap-1">
                    {decision.checks.map((check) => (
                        <li key={check.name} className="flex flex-wrap items-baseline gap-2">
                            <Badge variant={check.passed ? "success" : "destructive"}>
                                {check.passed ? "Met" : "Not met"}
                            </Badge>
                            <span>{checkSentence(check)}</span>
                        </li>
                    ))}
                </ul>
            )}
        </div>
    );
}

const VIEWS: Record<string, ComponentType<ViewProps>> = {
    classify: ClassifyResults,
    free_text: FreeTextResults,
    extract: ExtractResults,
    rewrite: RewriteResults,
    sql: SqlResults,
    answer: AnswerResults,
};

export const OWN_MISTAKES = new Set(["free_text", "extract", "rewrite", "sql", "answer"]);

export function PresetResults({ slug, version }: ViewProps) {
    const View = version.view ? VIEWS[version.view] : undefined;
    return View ? <View slug={slug} version={version} /> : null;
}
