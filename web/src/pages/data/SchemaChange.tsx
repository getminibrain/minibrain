import { IconReplace } from "@tabler/icons-react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Button, cn } from "obp-ui";
import { type ReactNode, useEffect, useState } from "react";
import { type DatasetSummary, api, unwrap } from "~/api/client";
import { keys } from "~/api/queries";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { UpdateVersion, useVersionRefresh } from "./DatasetVersions";

type Schemas = components["schemas"];
export type SchemaChange = Schemas["SchemaChangeInfo"];
export type ColumnSwap = Schemas["ColumnSwapInfo"];
export type SchemaCheck = Schemas["SchemaCheckRequest"];
export type ColumnChange = Schemas["ColumnChangeInfo"];

const FRAME: Record<Exclude<SchemaChange["tone"], "info">, string> = {
    warning: "border-warning/40 bg-warning-soft",
    destructive: "border-destructive/40 bg-destructive-soft",
};

const ROLE_WORDS = new Set([
    "input",
    "inputs",
    "label",
    "labels",
    "answer",
    "context",
    "query",
    "rows",
]);

function escaped(text: string): string {
    return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function ColumnText({ text, change }: { text: string; change: SchemaChange }) {
    const names = [...new Set(change.columns.map((item) => item.column))].filter(
        (name) => !ROLE_WORDS.has(name.toLowerCase()),
    );
    if (names.length === 0) {
        return <>{text}</>;
    }
    const pattern = new RegExp(`(?<![\\w.])(${names.map(escaped).join("|")})(?![\\w])`, "g");
    const parts = text.split(pattern);
    return (
        <>
            {parts.map((part, index) =>
                index % 2 === 1 ? (
                    <span key={`${index}-${part}`} className="font-mono">
                        {part}
                    </span>
                ) : (
                    part
                ),
            )}
        </>
    );
}

export function SchemaChangeNote({
    change,
    onSwap,
    pending = null,
    error = null,
    action,
}: {
    change: SchemaChange;
    onSwap?: (swap: ColumnSwap) => void;
    pending?: string | null;
    error?: unknown;
    action?: ReactNode;
}) {
    if (change.tone === "info") {
        return (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <p>
                    <StatusText tone="info">{change.title}</StatusText>
                    <span className="text-muted-foreground">
                        {" · "}
                        <ColumnText text={change.message} change={change} />
                    </span>
                </p>
                {action}
            </div>
        );
    }
    const swaps = onSwap ? change.swaps : [];
    return (
        <section
            aria-label="Source changes"
            className={cn(
                "flex flex-wrap items-start justify-between gap-3 rounded-md border p-3",
                FRAME[change.tone],
            )}
        >
            <div className="flex min-w-0 max-w-3xl flex-1 basis-64 flex-col gap-1">
                <StatusText tone={change.tone} className="whitespace-normal font-semibold">
                    {change.title}
                </StatusText>
                <p>
                    <ColumnText text={change.message} change={change} />
                </p>
                <ErrorLine error={error} />
            </div>
            {(swaps.length > 0 || action) && (
                <div className="flex flex-wrap items-center gap-2">
                    {action}
                    {swaps.map((swap) => (
                        <Button
                            key={`${swap.table}.${swap.column}`}
                            loading={pending === swap.column}
                            disabled={pending !== null}
                            onClick={() => onSwap?.(swap)}
                        >
                            <IconReplace />
                            Use <span className="font-mono">{swap.replacement}</span>
                        </Button>
                    ))}
                </div>
            )}
        </section>
    );
}

export function DatasetSchemaNote({
    dataset,
    canUpdate,
}: { dataset: DatasetSummary; canUpdate: boolean }) {
    const can = useCan();
    const refresh = useVersionRefresh(dataset.slug);
    const swap = useMutation({
        mutationFn: (item: ColumnSwap) =>
            unwrap(
                api.POST("/api/datasets/{slug}/schema/swap", {
                    params: { path: { slug: dataset.slug } },
                    body: { column: item.column, replacement: item.replacement },
                }),
            ),
        onSuccess: refresh,
    });
    const change = dataset.schema_change;
    if (!change) {
        return null;
    }
    return (
        <SchemaChangeNote
            change={change}
            onSwap={can.build ? (item) => swap.mutate(item) : undefined}
            pending={swap.isPending ? (swap.variables?.column ?? null) : null}
            error={swap.error}
            action={
                can.build && canUpdate && !change.blocking ? (
                    <UpdateVersion
                        dataset={dataset.slug}
                        seed={dataset.dataset_version?.sample?.seed}
                    />
                ) : undefined
            }
        />
    );
}

const SETTLE_MS = 400;

export function useDebounced<T>(value: T): T {
    const text = JSON.stringify(value) ?? "null";
    const [settled, setSettled] = useState(text);
    useEffect(() => {
        const timer = setTimeout(() => setSettled(text), SETTLE_MS);
        return () => clearTimeout(timer);
    }, [text]);
    return JSON.parse(settled) as T;
}

export function useSchemaCheck(slug: string | null, body: SchemaCheck | null) {
    return useQuery({
        queryKey: [...keys.dataset(slug ?? ""), "schema", body],
        queryFn: () =>
            unwrap(
                api.POST("/api/datasets/{slug}/schema", {
                    params: { path: { slug: slug ?? "" } },
                    body: body ?? {},
                }),
            ),
        enabled: slug !== null && body !== null,
        placeholderData: keepPreviousData,
        retry: false,
    });
}
