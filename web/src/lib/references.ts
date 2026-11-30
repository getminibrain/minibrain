import type { VersionInfo } from "~/api/client";
import type { ReferenceCost, ReferenceRunInfo } from "~/api/referenceQueries";
import { deviceTime, money } from "~/lib/cost";
import { percent } from "~/lib/format";

const SAME_BAND = 1.05;
const FRACTION_FROM = 10;

export function listPrice(cost: ReferenceCost | null | undefined): string {
    return cost?.per_1m !== null && cost?.per_1m !== undefined
        ? money(cost.per_1m, cost.currency)
        : "–";
}

function amount(value: number, currency: string): string {
    return value > 0
        ? money(value, currency)
        : (0).toLocaleString(undefined, {
              style: "currency",
              currency,
              currencyDisplay: "narrowSymbol",
              minimumFractionDigits: 2,
          });
}

export function listPrices(input: number, output: number, currency: string): string {
    if (input <= 0 && output <= 0) {
        return "No list price set";
    }
    return `${amount(input, currency)} in · ${amount(output, currency)} out per 1M tokens`;
}

export function runCost(cost: ReferenceCost | null | undefined): string {
    return cost ? money(cost.total, cost.currency) : "–";
}

export function scoredRuns(runs: ReferenceRunInfo[]): ReferenceRunInfo[] {
    const latest = new Map<string, ReferenceRunInfo>();
    for (const run of runs) {
        const key = `${run.provider}:${run.provider_model}:${run.name}`;
        const kept = latest.get(key);
        if (run.status === "ready" && run.score !== null && (!kept || kept.id < run.id)) {
            latest.set(key, run);
        }
    }
    return [...latest.values()].sort((left, right) => (right.score ?? 0) - (left.score ?? 0));
}

function share(ratio: number): string {
    if (ratio >= FRACTION_FROM) {
        return `1/${Math.round(ratio)} of its cost`;
    }
    if (ratio >= SAME_BAND) {
        return `${Math.round(100 / ratio)}% of its cost`;
    }
    if (ratio > 1 / SAME_BAND) {
        return "about its cost";
    }
    return `${(1 / ratio).toLocaleString(undefined, { maximumFractionDigits: 1 })}× its cost`;
}

export function costAgainst(version: VersionInfo, run: ReferenceRunInfo): string | null {
    const theirs = run.cost?.per_1m;
    if (!theirs || !run.cost) {
        return null;
    }
    const ours = version.cost;
    if (ours?.per_1m && ours.currency === run.cost.currency) {
        return `at ${share(theirs / ours.per_1m)}`;
    }
    const local = ours ? `; v${version.number} ${deviceTime(ours)} per 1M` : "";
    return `(${listPrice(run.cost)} per 1M tokens at list price${local})`;
}

export function comparison(version: VersionInfo, run: ReferenceRunInfo): string {
    const scores = `v${version.number} ${percent(version.score)}, ${run.name} ${percent(run.score)}`;
    const cost = costAgainst(version, run);
    if (!cost) {
        return scores;
    }
    return cost.startsWith("(") ? `${scores} ${cost}` : `${scores}, ${cost}`;
}
