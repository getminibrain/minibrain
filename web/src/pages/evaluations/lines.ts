import type { ModelRow, ModelVersionRow } from "~/api/client";
import { pointsSize } from "~/lib/format";

export type Line = { model: ModelRow; version: ModelVersionRow; live: ModelVersionRow | undefined };

export type Rank = "ready" | "regression" | "other";

export type Group = {
    model: ModelRow;
    measure: string | null;
    live: ModelVersionRow | undefined;
    candidate: Line | undefined;
    lines: Line[];
    rank: Rank;
};

const RANK_ORDER: Record<Rank, number> = { ready: 0, regression: 1, other: 2 };

export function linesOf(rows: ModelRow[]): Line[] {
    return rows
        .filter((row) => row.kind === "custom")
        .flatMap((model) => {
            const versions = model.versions ?? [];
            const live = versions.find((version) => version.live);
            return versions.map((version) => ({ model, version, live }));
        });
}

export function lineKey(line: Line): string {
    return `${line.model.key}@${line.version.number}`;
}

export function measureOf(model: ModelRow): string | null {
    return model.metric ?? model.versions?.find((version) => version.metric)?.metric ?? null;
}

export function namedLike(model: ModelRow, text: string): boolean {
    const wanted = text.trim().toLowerCase();
    return (
        !wanted ||
        model.name.toLowerCase().includes(wanted) ||
        model.key.toLowerCase().includes(wanted)
    );
}

export function change(line: Line): number | null {
    const { version, live } = line;
    if (!live || live === version || version.score === null || live.score === null) {
        return null;
    }
    return version.metric === live.metric ? version.score - live.score : null;
}

export function moved(line: Line): "better" | "worse" | "same" | null {
    const delta = change(line);
    if (delta === null) {
        return null;
    }
    if (pointsSize(delta) === "0.0") {
        return "same";
    }
    return delta > 0 ? "better" : "worse";
}

export function scored(version: ModelVersionRow): boolean {
    return version.status === "ready" && version.score !== null;
}

export function scoredTime(version: ModelVersionRow): number {
    return Date.parse(version.scored_at ?? version.created_at);
}

function newestFirst(left: Line, right: Line): number {
    return right.version.number - left.version.number;
}

export function rankOf(line: Line): Rank {
    const { version, live } = line;
    const direction = moved(line);
    if (!scored(version) || version.live) {
        return "other";
    }
    if (direction === "worse") {
        return "regression";
    }
    const unrivalled = !live || live.score === null;
    const passes = Boolean(version.promotion?.passed) && !version.base_refusal;
    return passes && (direction === "better" || unrivalled) ? "ready" : "other";
}

export function candidateOf(lines: Line[]): Line | undefined {
    const newer = lines.filter(
        ({ version, live }) => !version.live && (!live || version.number > live.number),
    );
    return newer.find((line) => scored(line.version)) ?? newer[0];
}

function latestTime(group: Group): number {
    const line = group.candidate ?? group.lines[0];
    return line ? scoredTime(line.version) : 0;
}

export function byPriority(left: Group, right: Group): number {
    return RANK_ORDER[left.rank] - RANK_ORDER[right.rank] || latestTime(right) - latestTime(left);
}

export function groupsOf(lines: Line[]): Group[] {
    const byModel = new Map<string, Line[]>();
    for (const line of lines) {
        byModel.set(line.model.key, [...(byModel.get(line.model.key) ?? []), line]);
    }
    return [...byModel.values()]
        .map((members): Group => {
            const ordered = [...members].sort(newestFirst);
            const { model, live } = ordered[0];
            const candidate = candidateOf(ordered);
            return {
                model,
                measure: measureOf(model),
                live,
                candidate,
                lines: ordered,
                rank: candidate ? rankOf(candidate) : "other",
            };
        })
        .sort(byPriority);
}
