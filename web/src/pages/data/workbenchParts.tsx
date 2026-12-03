import { useBlocker } from "@tanstack/react-router";
import { ConfirmDialog, StatusDot, TabsList, TabsTrigger } from "obp-ui";
import { useEffect, useRef } from "react";
import type { SourceSummary } from "~/api/client";
import type { FixContext, Limits } from "./QualityTab";
import type { Focus, QueryShape } from "./QueryPreview";
import type { SchemaCheck } from "./SchemaChange";
import { affectedStep, wrappedSql } from "./cleanup";
import type { Details } from "./detailsForm";
import { type Draft, chosenSources } from "./draft";
import { compilable } from "./mapping";
import { mentions } from "./sql";
import type { Steps } from "./steps";

export const RUN_KEYS =
    typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.userAgent)
        ? "⌘↵"
        : "Ctrl+↵";

export function queriedSources(
    draft: Draft,
    sources: SourceSummary[],
    alias: SourceSummary | null,
): SourceSummary[] {
    if (draft.mode === "columns") {
        return chosenSources(draft, sources);
    }
    const named = sources.filter((source) => mentions(draft.sql, source.table));
    return alias && !named.includes(alias) && mentions(draft.sql, "source")
        ? [...named, alias]
        : named;
}

export function rowsToRead(found: SourceSummary[]): number | null {
    let total = 0;
    for (const source of found) {
        if (source.rows === null || source.rows === undefined) {
            return null;
        }
        total += source.rows;
    }
    return total;
}

export function schemaCheckOf(draft: Draft, sources: SourceSummary[]): SchemaCheck | null {
    if (draft.mode === "sql") {
        const sql = draft.sql.trim();
        return sql ? { sql } : null;
    }
    const ids = chosenSources(draft, sources).map((item) => item.id);
    return ids.length > 0 ? { source_ids: ids, mapping: compilable(draft.mapping) } : null;
}

export function waitingText(settled: string | null, stale: boolean): string | null {
    if (!stale) {
        return null;
    }
    return settled === null
        ? "Large sources: press Run to preview"
        : "Changed since the last run: press Run to update";
}

export function useRunKey(run: () => void) {
    const latest = useRef(run);
    latest.current = run;
    useEffect(() => {
        const onKey = (event: KeyboardEvent) => {
            if (
                event.key !== "Enter" ||
                !(event.metaKey || event.ctrlKey) ||
                event.defaultPrevented
            ) {
                return;
            }
            event.preventDefault();
            latest.current();
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, []);
}

export type Fixed = { done: string; before: number; live: string | null };

export type Focusing = { focus: Focus; on: string };

export function fixContext(shape: QueryShape | undefined, limits: Limits | null): FixContext {
    const quality = shape?.quality;
    const usable = quality ? quality.rows - quality.empty : 0;
    const average = quality && quality.labels > 0 ? Math.ceil(usable / quality.labels) : 0;
    return {
        limits,
        perLabel: Math.max(limits?.minLabelRows ?? 1, average, 1),
        rare: Boolean(quality && limits && quality.smallest_label < limits.minLabelRows),
    };
}

export function focusedSql(focus: Focus | null, settled: string | null, limits: Limits | null) {
    if (!focus || !settled || !limits) {
        return null;
    }
    const step = affectedStep(focus.check, limits, focus.majority);
    return step ? wrappedSql(settled, step) : null;
}

export function useLeaveGuard(dirty: boolean) {
    const leaving = useRef(false);
    const blocks = () => dirty && !leaving.current;
    const blocker = useBlocker({
        shouldBlockFn: blocks,
        enableBeforeUnload: blocks,
        withResolver: true,
    });
    const dialog = (
        <ConfirmDialog
            open={blocker.status === "blocked"}
            onOpenChange={(open) => {
                if (!open) {
                    blocker.reset?.();
                }
            }}
            title="Leave without saving?"
            description="The changes you made here are not saved."
            confirmLabel="Leave"
            destructive
            onConfirm={() => blocker.proceed?.()}
        />
    );
    return {
        dialog,
        release: () => {
            leaving.current = true;
        },
    };
}

export function useFocusWithin(focus: boolean) {
    const box = useRef<HTMLElement>(null);
    useEffect(() => {
        if (!focus) {
            return;
        }
        let tries = 0;
        const timer = window.setInterval(() => {
            const target = box.current?.querySelector<HTMLElement>(
                "[contenteditable='true'], #dataset-source",
            );
            tries += 1;
            if (target || tries > 40) {
                window.clearInterval(timer);
                box.current?.scrollIntoView({ block: "start" });
                target?.focus();
            }
        }, 50);
        return () => window.clearInterval(timer);
    }, [focus]);
    return box;
}

export type Stage = "query" | "steps" | "details";

function StageMark({ problem, count }: { problem: string | null; count: number }) {
    if (problem) {
        return <StatusDot tone="destructive" size="sm" label={problem} />;
    }
    return count > 0 ? (
        <span className="text-sm text-muted-foreground tabular-nums">{count}</span>
    ) : null;
}

export function StageTabs({
    steps,
    stepsProblem,
    details,
    detailsProblem,
}: {
    steps: Steps;
    stepsProblem: string | null;
    details: Details;
    detailsProblem: string | null;
}) {
    const picked = steps.steps.length + (steps.recognisers.length > 0 ? 1 : 0);
    const filled = [details.description.trim() !== "", details.tags.trim() !== ""].filter(
        Boolean,
    ).length;
    return (
        <div className="flex h-10 shrink-0 items-end border-b px-3">
            <TabsList variant="line" size="sm" aria-label="Dataset sections" className="h-9">
                <TabsTrigger value="query">Query</TabsTrigger>
                <TabsTrigger value="steps">
                    Steps
                    <StageMark problem={stepsProblem} count={picked} />
                </TabsTrigger>
                <TabsTrigger value="details">
                    Details
                    <StageMark problem={detailsProblem} count={filled} />
                </TabsTrigger>
            </TabsList>
        </div>
    );
}
