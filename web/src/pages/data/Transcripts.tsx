import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "obp-ui";
import { ChatBubble } from "obp-ui/chat";
import { api, unwrap } from "~/api/client";
import { usePresets } from "~/api/queries";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { asCode, count } from "~/lib/format";
import { type AppliedStep, STEP_TITLES, type Steps, namedSteps } from "./steps";

export type TranscriptsData = components["schemas"]["TranscriptsInfo"];

export type Viewpoint = { model: string | null; preset: string | null };

export const DEFAULT_VIEW: Viewpoint = { model: null, preset: null };

const SHOWN_ROWS = 200;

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
            <SelectTrigger aria-label="Show as" className="w-72">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {models.map((model) => (
                    <SelectItem key={model.slug} value={`model:${model.slug}`}>
                        {`As ${model.name} trains`}
                    </SelectItem>
                ))}
                {presets.map((preset) => (
                    <SelectItem key={preset.key} value={`preset:${preset.key}`}>
                        {`As a new ${preset.label} model`}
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

function StepEffects({ data }: { data: TranscriptsData }) {
    if (!data.steps?.length) {
        return null;
    }
    return (
        <section aria-label="Steps" className="flex flex-col gap-2">
            <h3 className="font-medium">{`Steps on the first ${count(data.rows)} rows`}</h3>
            <StepEffectList steps={data.steps} />
        </section>
    );
}

function Transcript({
    index,
    item,
}: {
    index: number;
    item: TranscriptsData["transcripts"][number];
}) {
    return (
        <li className="flex flex-col gap-4 rounded-lg border p-4">
            <div className="flex items-baseline justify-between gap-3">
                <span className="font-medium tabular-nums">{`Example ${index + 1}`}</span>
                {item.changed_by && item.changed_by.length > 0 && (
                    <span className="truncate text-sm text-muted-foreground">
                        {`Changed by ${namedSteps(item.changed_by)}`}
                    </span>
                )}
            </div>
            {item.messages.map((message, at) =>
                message.role === "system" ? (
                    <div
                        key={`${at}:${message.role}`}
                        className="flex flex-col gap-1 border-l-2 pl-3"
                    >
                        <span className="text-sm text-muted-foreground">System</span>
                        <p className="line-clamp-3 text-sm whitespace-pre-wrap">
                            {message.content}
                        </p>
                    </div>
                ) : (
                    <ChatBubble
                        key={`${at}:${message.role}`}
                        variant="plain"
                        role={message.role === "assistant" ? "assistant" : "user"}
                        text={
                            message.role === "assistant" ? asCode(message.content) : message.content
                        }
                    />
                ),
            )}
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
        ) : (
            <p className="px-3 py-2 text-muted-foreground">
                {loading ? "Loading examples…" : "No examples yet."}
            </p>
        );
    }
    return (
        <div className="flex max-w-3xl flex-col gap-6 p-panel">
            <div className="flex flex-col gap-2">
                <div className="flex flex-wrap items-center gap-3">
                    <ViewPicker data={data} models={models} onView={onView} />
                    {loading && <span className="text-sm text-muted-foreground">Updating…</span>}
                </div>
                <p className="text-sm text-muted-foreground">
                    {`The first ${count(data.transcripts.length)} examples as a model trains on them: the system prompt, then the turns and the answer.`}
                    {data.rows >= SHOWN_ROWS
                        ? ` Steps ran on the first ${count(SHOWN_ROWS)} rows.`
                        : ""}
                </p>
            </div>
            <ErrorLine error={error} />
            <StepEffects data={data} />
            {data.transcripts.length === 0 ? (
                <p className="text-muted-foreground">No row has both an input and an answer yet.</p>
            ) : (
                <ol className="flex flex-col gap-4">
                    {data.transcripts.map((item, index) => (
                        <Transcript
                            key={`${index}:${item.messages[1]?.content ?? ""}`}
                            index={index}
                            item={item}
                        />
                    ))}
                </ol>
            )}
        </div>
    );
}
