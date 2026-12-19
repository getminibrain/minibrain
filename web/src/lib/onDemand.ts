import type { ModelRow } from "~/api/client";

export const UNLOADED = "Unloaded";
export const LOADING = "Loading";

export function loadTime(seconds: number): string {
    if (seconds < 90) {
        return `${Math.max(1, Math.round(seconds))} s`;
    }
    return `${Math.round(seconds / 60)} min`;
}

export function loadsNext(row: ModelRow): string {
    const seconds = row.deployment.load_seconds;
    const about = seconds === null || seconds === undefined ? "" : ` in about ${loadTime(seconds)}`;
    return `loads on the next request${about}`;
}

export function unloadedText(row: ModelRow): string {
    return `${UNLOADED} · ${loadsNext(row)}`;
}

export function unloadedDetail(row: ModelRow): string {
    const reason = row.deployment.unload_reason;
    const why = reason ? ` ${reason.replace(/\.$/, "")}.` : "";
    return `Placement took its GPUs for other work.${why} It is not down: the next request loads it and waits for it.`;
}
