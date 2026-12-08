import { IconArrowRight, IconCheck, IconRoute } from "@tabler/icons-react";
import { Button, Link, Skeleton, cn } from "obp-ui";
import type { ModelRow } from "~/api/client";
import { useDatasets, useKeys } from "~/api/queries";
import { SectionError } from "~/components/ErrorState";
import { PanelSection } from "~/components/Section";
import { SkeletonBar } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { AddDemoDataButton } from "../data/AddDemoData";
import type { HomeData } from "./data";
import { type Step, connected, deployedModel, scoredVersions, stepsOf, trained } from "./steps";

type Stage = Step & { value: string; unit: string; link: string };

function Progress({ stages }: { stages: Stage[] }) {
    return (
        <span aria-hidden="true" className="flex w-24 gap-0.5">
            {stages.map((stage) => (
                <span
                    key={stage.id}
                    className={cn(
                        "h-1.5 flex-1 rounded-sm",
                        stage.done ? "bg-success" : "bg-muted",
                    )}
                />
            ))}
        </span>
    );
}

function columnsOf(stages: Stage[], next: Stage | undefined): string {
    return stages
        .map((stage) => (stage === next ? "minmax(max-content, 1fr)" : "minmax(0, 1fr)"))
        .join(" ");
}

function many(value: number, one: string, other: string): string {
    return value === 1 ? one : other;
}

function connections(models: ModelRow[], keys: number | undefined) {
    if (keys !== undefined) {
        return { value: count(keys), unit: many(keys, "API key", "API keys") };
    }
    const linked = models.filter(connected).length;
    return { value: count(linked), unit: many(linked, "model with a key", "models with a key") };
}

function stagesOf(
    models: ModelRow[],
    datasets: number | undefined,
    requests: number,
    keys: number | undefined,
): Stage[] {
    const steps = stepsOf(models, datasets ?? 0);
    const step = (id: string) => steps.find((item) => item.id === id) as Step;
    const trainedCount = models.filter(trained).length;
    const scoredCount = models.reduce((sum, model) => sum + scoredVersions(model), 0);
    const live = models.filter(deployedModel).length;
    return [
        {
            ...step("data"),
            title: "Data",
            value: count(datasets),
            unit: many(datasets ?? 0, "dataset", "datasets"),
            link: "/data",
        },
        {
            ...step("model"),
            title: "Models",
            value: count(models.length),
            unit: many(models.length, "custom model", "custom models"),
            link: "/models",
        },
        {
            ...step("train"),
            title: "Trained",
            value: count(trainedCount),
            unit: `of ${count(models.length)} trained`,
            link: "/training",
        },
        {
            ...step("evaluate"),
            title: "Evaluated",
            value: count(scoredCount),
            unit: many(scoredCount, "version scored", "versions scored"),
            link: "/evaluations",
        },
        {
            ...step("deploy"),
            title: "Live",
            value: count(live),
            unit: many(live, "model serving", "models serving"),
            link: "/models",
        },
        {
            ...step("connect"),
            title: "Connected",
            ...connections(models, keys),
            link: "/api-keys",
        },
        {
            id: "run",
            title: "Requests",
            detail: "Apps call /v1 with the model's API name.",
            action: "Open Monitoring",
            href: "/monitor?range=7d",
            done: requests > 0 && models.some(connected),
            value: count(requests),
            unit: "in the last 7 days",
            link: "/monitor?range=7d",
        },
    ];
}

type Band = "done" | "next" | "todo";

const BANDS: Record<Band, string> = {
    done: "bg-success/10 text-success",
    next: "bg-primary/10 text-primary",
    todo: "text-muted-foreground",
};

function bandOf(stage: Stage, next: boolean): Band {
    if (stage.done) {
        return "done";
    }
    return next ? "next" : "todo";
}

function StageTitle({ stage, band }: { stage: Stage; band: Band }) {
    return (
        <span
            className={cn(
                "-mx-4 -mt-3 mb-2 flex items-center gap-2 px-4 py-2 text-sm",
                BANDS[band],
            )}
        >
            {band === "done" && (
                <IconCheck aria-hidden="true" className="size-4 shrink-0" strokeWidth={3} />
            )}
            {band === "next" && (
                <IconArrowRight aria-hidden="true" className="size-4 shrink-0" strokeWidth={2.5} />
            )}
            <span className="truncate">{stage.title}</span>
            <span className="sr-only">{stage.done ? ", done" : ", not done"}</span>
        </span>
    );
}

function StagePlaceholder({ stage, button }: { stage: Stage; button: boolean }) {
    return (
        <li className="flex min-w-0 flex-col justify-between gap-3 px-4 py-3">
            <div className="flex min-w-0 flex-col gap-0.5">
                <StageTitle stage={stage} band="todo" />
                <SkeletonBar className="w-10 text-2xl" />
                <SkeletonBar small className="w-24" />
            </div>
            {button && <Skeleton className="h-8 w-32" />}
        </li>
    );
}

function StageCell({
    stage,
    next,
    actions,
    fresh,
}: {
    stage: Stage;
    next: boolean;
    actions: boolean;
    fresh: boolean;
}) {
    return (
        <li className="flex min-w-0 flex-col justify-between gap-3 px-4 py-3">
            <div className="flex min-w-0 flex-col gap-0.5">
                <StageTitle stage={stage} band={bandOf(stage, next)} />
                <Link
                    href={stage.link}
                    className="w-fit text-2xl font-semibold text-foreground tabular-nums hover:underline"
                >
                    {stage.value}
                </Link>
                <span className="truncate text-sm text-muted-foreground tabular-nums">
                    {stage.unit}
                </span>
            </div>
            {next && actions && (
                <div className="flex flex-wrap items-center gap-2">
                    <Button asChild className="w-fit">
                        <Link href={stage.href}>
                            {stage.action}
                            <IconArrowRight aria-hidden="true" />
                        </Link>
                    </Button>
                    {fresh && stage.id === "data" && <AddDemoDataButton />}
                </div>
            )}
        </li>
    );
}

export function JourneyStrip({ data }: { data: HomeData }) {
    const can = useCan();
    const datasets = useDatasets(can.build);
    const apiKeys = useKeys(can.build);
    const models = data.custom.data ?? [];
    const stages = stagesOf(
        models,
        datasets.data?.length,
        data.usage?.total ?? 0,
        apiKeys.data?.filter(
            (key) => key.all_models || key.models.some((model) => model.kind === "custom"),
        ).length,
    ).filter((stage) => can.build || stage.id !== "data");
    const loading =
        data.custom.isLoading || data.all.isLoading || datasets.isLoading || apiKeys.isLoading;
    const failed = [data.custom, data.all, datasets, apiKeys].find((query) => query.error);
    const next = loading ? undefined : stages.find((stage) => !stage.done);
    const done = stages.filter((stage) => stage.done).length;
    const fresh = models.length === 0 && datasets.data?.length === 0;
    return (
        <PanelSection
            bare
            icon={IconRoute}
            title="From data to an app"
            description={
                failed && !loading ? undefined : (
                    <span className="flex items-center gap-3">
                        <Progress stages={stages} />
                        {loading ? (
                            <SkeletonBar className="w-64" />
                        ) : done === stages.length ? (
                            "Every step has run. Improve with feedback and new data."
                        ) : (
                            `${done} of ${stages.length} steps have run on this install.`
                        )}
                    </span>
                )
            }
        >
            {loading && <output className="sr-only">Loading the steps</output>}
            {failed && !loading ? (
                <div className="rounded-lg border bg-card">
                    <SectionError error={failed.error} retry={failed.refetch} />
                </div>
            ) : (
                <ol
                    aria-busy={loading || undefined}
                    className="grid divide-x overflow-clip rounded-lg border bg-card"
                    style={{ gridTemplateColumns: columnsOf(stages, can.build ? next : undefined) }}
                >
                    {stages.map((stage, index) =>
                        loading ? (
                            <StagePlaceholder
                                key={stage.id}
                                stage={stage}
                                button={can.build && index === 0}
                            />
                        ) : (
                            <StageCell
                                key={stage.id}
                                stage={stage}
                                next={stage === next}
                                actions={can.build}
                                fresh={fresh}
                            />
                        ),
                    )}
                </ol>
            )}
        </PanelSection>
    );
}
