import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "obp-ui";
import { ChatBubble } from "obp-ui/chat";
import { api, unwrap } from "~/api/client";
import { usePresets } from "~/api/queries";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { asCode, count } from "~/lib/format";
import { type AppliedStep, STEP_TITLES, type Steps, namedSteps } from "./steps";

export type TranscriptsData = components["schemas"]["TranscriptsInfo"];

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
            <SelectTrigger id="transcripts-view" className="w-full max-w-72">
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
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
            {steps.map((step) => (
                <div key={step.step} className="flex min-w-0 flex-col gap-0.5">
                    <dt>{STEP_TITLES[step.step]}</dt>
                    <dd className="text-sm text-muted-foreground">
                        <span className="tabular-nums">
                            {`${count(step.rows_in)} → ${count(step.rows_out)} rows. `}
                        </span>
                        {step.detail}
                    </dd>
                </div>
            ))}
        </dl>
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
    return (
        <div className="flex flex-col gap-4 border-b px-3 py-3">
            <dl className="grid max-w-3xl grid-cols-[7rem_minmax(0,1fr)] items-baseline gap-x-3 gap-y-2">
                <dt className="text-muted-foreground">
                    <label htmlFor="transcripts-view">Shown for</label>
                </dt>
                <dd className="flex min-w-0 items-center gap-3">
                    <ViewPicker data={data} models={models} onView={onView} />
                    {loading && (
                        <span className="shrink-0 text-sm text-muted-foreground">Updating…</span>
                    )}
                </dd>
                <dt className="text-muted-foreground">System prompt</dt>
                <dd className="line-clamp-4 min-w-0 whitespace-pre-wrap" title={data.system}>
                    {data.system || "–"}
                </dd>
                <dt className="text-muted-foreground">Examples</dt>
                <dd className="min-w-0 tabular-nums">{`First ${count(data.transcripts.length)}`}</dd>
            </dl>
            {data.steps && data.steps.length > 0 && (
                <section aria-label="Steps" className="flex flex-col gap-2">
                    <h3 className="font-medium">{`Steps on the first ${count(data.rows)} rows`}</h3>
                    <StepEffectList steps={data.steps} />
                </section>
            )}
        </div>
    );
}

type Message = TranscriptsData["transcripts"][number]["messages"][number];

function Turn({ message }: { message: Message }) {
    if (message.role === "system") {
        return (
            <div className="flex flex-col gap-1 border-l-2 pl-3">
                <span className="text-sm text-muted-foreground">System</span>
                <p className="line-clamp-3 text-sm whitespace-pre-wrap">{message.content}</p>
            </div>
        );
    }
    return (
        <ChatBubble
            variant="plain"
            role={message.role === "assistant" ? "assistant" : "user"}
            text={message.role === "assistant" ? asCode(message.content) : message.content}
        />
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
    return (
        <li
            aria-label={`Example ${index + 1}`}
            className="grid grid-cols-[2rem_minmax(0,48rem)] gap-x-2 px-3 py-4"
        >
            <span className="pt-1.5 font-mono text-sm text-muted-foreground tabular-nums">
                {index + 1}
            </span>
            <div className="flex min-w-0 flex-col gap-3">
                {turns.map((message, at) => (
                    <Turn key={`${at}:${message.role}`} message={message} />
                ))}
                {item.changed_by && item.changed_by.length > 0 && (
                    <span className="text-sm text-muted-foreground">
                        {`Changed by ${namedSteps(item.changed_by)}`}
                    </span>
                )}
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
            <SkeletonRows label="Loading examples" rows={5} lines={2} rowClassName="px-3 py-2" />
        ) : (
            <p className="px-3 py-2 text-muted-foreground">No examples yet.</p>
        );
    }
    return (
        <div className="flex flex-col">
            <TranscriptsHeader data={data} loading={loading} models={models} onView={onView} />
            {Boolean(error) && (
                <div className="border-b px-3 py-2">
                    <ErrorLine error={error} />
                </div>
            )}
            {data.transcripts.length === 0 ? (
                <p className="px-3 py-2 text-muted-foreground">
                    No row has both an input and an answer yet.
                </p>
            ) : (
                <ol className="flex flex-col divide-y">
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
