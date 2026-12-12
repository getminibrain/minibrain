import { IconCircleCheck, IconTerminal2, IconWand } from "@tabler/icons-react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, cn } from "obp-ui";
import { useState } from "react";
import { api, unwrap } from "~/api/client";
import { usePresets } from "~/api/queries";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { count } from "~/lib/format";
import { LabelChip, isShortLabel } from "./labelChip";
import { type AppliedStep, STEP_TITLES, type Steps, namedSteps } from "./steps";

type TranscriptsData = components["schemas"]["TranscriptsInfo"];

export type Viewpoint = { model: string | null; preset: string | null };

export const DEFAULT_VIEW: Viewpoint = { model: null, preset: null };

function viewKey(view: Viewpoint): string {
    return view.model ? `model:${view.model}` : view.preset ? `preset:${view.preset}` : "";
}

function viewOf(key: string): Viewpoint {
    const [kind, value] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
    return kind === "model" ? { model: value, preset: null } : { model: null, preset: value };
}

export function useQueryTranscripts({
    dataset,
    sql,
    steps,
    view,
    run,
    enabled,
}: {
    dataset: string | null;
    sql: string | null;
    steps: Steps;
    view: Viewpoint;
    run: string;
    enabled: boolean;
}) {
    return useQuery({
        queryKey: ["query-preview", dataset, sql, "transcripts", steps, view],
        queryFn: ({ signal }) => {
            const body = {
                sql: sql ?? "",
                run,
                steps: steps.steps,
                recognisers: steps.recognisers,
                preset: view.preset,
                model: view.model,
            };
            return unwrap(
                dataset
                    ? api.POST("/api/datasets/{slug}/query/transcripts", {
                          params: { path: { slug: dataset } },
                          body,
                          signal,
                      })
                    : api.POST("/api/query/transcripts", { body, signal }),
            );
        },
        enabled: enabled && sql !== null,
        placeholderData: keepPreviousData,
        retry: false,
        staleTime: 60_000,
        gcTime: 60_000,
    });
}

export function useVersionTranscripts(id: number, view: Viewpoint, enabled: boolean) {
    return useQuery({
        queryKey: ["dataset-version", id, "transcripts", view],
        queryFn: () =>
            unwrap(
                api.GET("/api/dataset-versions/{dataset_version_id}/transcripts", {
                    params: {
                        path: { dataset_version_id: id },
                        query: { preset: view.preset, model: view.model },
                    },
                }),
            ),
        enabled,
        placeholderData: keepPreviousData,
    });
}

function ViewPicker({
    data,
    models,
    onView,
}: {
    data: TranscriptsData;
    models: { slug: string; name: string }[];
    onView: (view: Viewpoint) => void;
}) {
    const presets = usePresets().data?.presets ?? [];
    const current = viewKey({ model: data.model ?? null, preset: data.preset });
    return (
        <Select value={current} onValueChange={(next) => next && onView(viewOf(String(next)))}>
            <SelectTrigger id="transcripts-view" className="w-full max-w-80">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {models.map((model) => (
                    <SelectItem
                        key={model.slug}
                        value={`model:${model.slug}`}
                        description="Trains on this dataset"
                    >
                        {model.name}
                    </SelectItem>
                ))}
                {presets.map((preset) => (
                    <SelectItem
                        key={preset.key}
                        value={`preset:${preset.key}`}
                        description={preset.hint}
                    >
                        {`New ${preset.label} model`}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export function StepEffectList({ steps }: { steps: AppliedStep[] }) {
    return (
        <ul className="flex flex-col divide-y rounded-lg border bg-card">
            {steps.map((step) => {
                const changed = step.rows_in !== step.rows_out || !/^no /i.test(step.detail);
                return (
                    <li key={step.step} className="flex items-start gap-3 px-3 py-2.5">
                        <IconCircleCheck
                            aria-hidden="true"
                            className={cn(
                                "mt-0.5 size-4 shrink-0",
                                changed ? "text-success" : "text-muted-foreground",
                            )}
                        />
                        <span className="flex min-w-0 flex-1 flex-col">
                            <span className="font-medium">{STEP_TITLES[step.step]}</span>
                            <span className="text-sm text-muted-foreground">{step.detail}</span>
                        </span>
                        <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                            {`${count(step.rows_in)} → ${count(step.rows_out)}`}
                        </span>
                    </li>
                );
            })}
        </ul>
    );
}

const PROMPT_LINES = 3;

function SystemPrompt({ text }: { text: string }) {
    const [open, setOpen] = useState(false);
    const long = text.split("\n").length > PROMPT_LINES || text.length > 220;
    return (
        <section
            aria-label="System prompt"
            className="flex flex-col gap-1.5 rounded-lg border bg-secondary/60 px-3 py-2.5"
        >
            <div className="flex min-h-6 items-center gap-2">
                <IconTerminal2
                    aria-hidden="true"
                    className="size-4 shrink-0 text-muted-foreground"
                />
                <h3 className="text-sm font-medium">System prompt</h3>
                <span className="text-sm text-muted-foreground">before every example</span>
                {long && (
                    <Button
                        variant="link"
                        size="sm"
                        className="ml-auto h-auto p-0 text-sm"
                        onClick={() => setOpen(!open)}
                    >
                        {open ? "Show less" : "Show all"}
                    </Button>
                )}
            </div>
            <p
                className={cn(
                    "text-sm break-words whitespace-pre-wrap text-muted-foreground",
                    !open && "line-clamp-3",
                )}
            >
                {text || "None"}
            </p>
        </section>
    );
}

function TranscriptsHeader({
    data,
    loading,
    models,
    onView,
}: {
    data: TranscriptsData;
    loading: boolean;
    models: { slug: string; name: string }[];
    onView: (view: Viewpoint) => void;
}) {
    const shown = data.transcripts.length;
    const applied = data.steps?.length ?? 0;
    const meta = loading
        ? "Updating…"
        : [
              `First ${count(shown)} ${shown === 1 ? "example" : "examples"}`,
              applied > 0 && `${count(applied)} ${applied === 1 ? "step" : "steps"} applied`,
          ]
              .filter(Boolean)
              .join(" · ");
    return (
        <div className="flex flex-col gap-4 px-4 pt-4 pb-2">
            <div className="flex flex-col gap-1.5">
                <label htmlFor="transcripts-view" className="text-sm text-muted-foreground">
                    As a
                </label>
                <ViewPicker data={data} models={models} onView={onView} />
                <span className="text-sm text-muted-foreground tabular-nums">{meta}</span>
            </div>
            <SystemPrompt text={data.system} />
            {data.steps && data.steps.length > 0 && (
                <section aria-label="Steps" className="flex flex-col gap-2">
                    <h3 className="text-sm font-medium">
                        {`What the steps did to the first ${count(data.rows)} ${data.rows === 1 ? "row" : "rows"}`}
                    </h3>
                    <StepEffectList steps={data.steps} />
                </section>
            )}
        </div>
    );
}

type Message = TranscriptsData["transcripts"][number]["messages"][number];

const ROLES: Record<string, string> = { system: "System", user: "User", assistant: "Answer" };
const PLACEHOLDER = /(\[[A-Za-z][A-Za-z ]{1,30}\])/;

function Marked({ text }: { text: string }) {
    return (
        <>
            {text.split(PLACEHOLDER).map((part, index) =>
                index % 2 === 1 ? (
                    <mark
                        key={`${index}:${part}`}
                        className="rounded-sm bg-accent px-0.5 text-accent-foreground"
                    >
                        {part}
                    </mark>
                ) : (
                    part
                ),
            )}
        </>
    );
}

function Content({ message }: { message: Message }) {
    if (message.role === "assistant") {
        if (isShortLabel(message.content)) {
            return <LabelChip label={message.content} />;
        }
        return (
            <pre className="font-mono text-sm break-words whitespace-pre-wrap text-foreground">
                {message.content || "–"}
            </pre>
        );
    }
    return (
        <p
            className={cn(
                "break-words whitespace-pre-wrap",
                message.role === "system" && "line-clamp-3 text-muted-foreground",
            )}
        >
            <Marked text={message.content} />
        </p>
    );
}

function Bubble({ message }: { message: Message }) {
    const answer = message.role === "assistant";
    return (
        <div className={cn("flex flex-col gap-1", answer ? "items-start pr-8" : "items-end pl-8")}>
            <span className="px-1 text-sm text-muted-foreground">
                {ROLES[message.role] ?? message.role}
            </span>
            <div
                className={cn(
                    "max-w-full rounded-lg border px-3 py-2",
                    answer
                        ? "border-primary/25 bg-accent/40 text-foreground"
                        : "bg-secondary text-foreground",
                )}
            >
                <Content message={message} />
            </div>
        </div>
    );
}

function Transcript({
    index,
    item,
    system,
}: {
    index: number;
    item: TranscriptsData["transcripts"][number];
    system: string;
}) {
    const turns = item.messages.filter(
        (message) => message.role !== "system" || message.content !== system,
    );
    const changed = item.changed_by ?? [];
    return (
        <li
            aria-label={`Example ${index + 1}`}
            className="flex flex-col gap-3 rounded-lg border bg-card px-3 py-3"
        >
            <div className="flex min-h-6 flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-sm font-medium text-muted-foreground tabular-nums">
                    {`Example ${index + 1}`}
                </span>
                {changed.length > 0 && (
                    <span className="ml-auto inline-flex min-w-0 items-center gap-1 rounded-md border px-1.5 text-sm text-muted-foreground">
                        <IconWand aria-hidden="true" className="size-3.5 shrink-0" />
                        <span className="truncate">{namedSteps(changed)}</span>
                    </span>
                )}
            </div>
            <div className="flex max-w-4xl flex-col gap-2.5">
                {turns.map((message, at) => (
                    <Bubble key={`${at}:${message.role}`} message={message} />
                ))}
            </div>
        </li>
    );
}

export function TranscriptsView({
    data,
    loading,
    error,
    models = [],
    onView,
}: {
    data: TranscriptsData | undefined;
    loading: boolean;
    error: unknown;
    models?: { slug: string; name: string }[];
    onView: (view: Viewpoint) => void;
}) {
    if (!data) {
        return error ? (
            <div className="p-panel">
                <ErrorLine error={error} />
            </div>
        ) : loading ? (
            <SkeletonRows label="Loading examples" rows={5} lines={2} rowClassName="px-4 py-3" />
        ) : (
            <p className="px-4 py-3 text-muted-foreground">No examples yet.</p>
        );
    }
    return (
        <div className="flex flex-col">
            <TranscriptsHeader data={data} loading={loading} models={models} onView={onView} />
            {Boolean(error) && (
                <div className="px-4 py-2">
                    <ErrorLine error={error} />
                </div>
            )}
            {data.transcripts.length === 0 ? (
                <p className="px-4 py-3 text-muted-foreground">
                    No row has both an input and an answer yet.
                </p>
            ) : (
                <ol className="flex flex-col gap-3 px-4 pt-2 pb-4">
                    {data.transcripts.map((item, index) => (
                        <Transcript
                            key={`${index}:${item.messages[1]?.content ?? ""}`}
                            index={index}
                            item={item}
                            system={data.system}
                        />
                    ))}
                </ol>
            )}
        </div>
    );
}
