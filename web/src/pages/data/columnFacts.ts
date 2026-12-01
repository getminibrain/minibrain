import type { SourceStats, SourceSummary } from "~/api/client";

export type ColumnFacts = {
    name: string;
    type: string;
    samples: string[];
    distinct: number | null;
};

export type Suggestion = { input: string; label: string };

const SAMPLES = 3;

function merged(lists: string[][]): string[] {
    return [...new Set(lists.flat())].slice(0, SAMPLES);
}

export function columnFacts(
    sources: SourceSummary[],
    stats: (SourceStats | undefined)[],
    names: string[],
): ColumnFacts[] {
    return names.map((name) => {
        const found = stats.map((item) => item?.columns.find((column) => column.name === name));
        const known = found.filter((column) => column !== undefined);
        const type =
            known[0]?.type ??
            sources[0]?.columns.find((column) => column.name === name)?.type ??
            "";
        return {
            name,
            type,
            samples: merged(known.map((column) => column.samples ?? [])),
            distinct: known.length > 0 ? Math.max(...known.map((column) => column.distinct)) : null,
        };
    });
}

export function statsSuggestion(
    stats: SourceStats | undefined,
    names: string[],
): Suggestion | null {
    if (!stats?.suggested_input) {
        return null;
    }
    const usable = (name: string | null | undefined) => (name && names.includes(name) ? name : "");
    const input = usable(stats.suggested_input);
    return input ? { input, label: usable(stats.suggested_label) } : null;
}
