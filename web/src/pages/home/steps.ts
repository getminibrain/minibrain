import type { ModelRow } from "~/api/client";
import { type ModelTab, modelPageHref } from "~/lib/modelLinks";

export type Step = {
    id: string;
    title: string;
    action: string;
    href: string;
    done: boolean;
};

function newest(models: ModelRow[]): ModelRow | undefined {
    return [...models].sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
}

export function trained(model: ModelRow): boolean {
    return (model.versions ?? []).some(
        (version) => version.kind !== "prompt" && version.status === "ready",
    );
}

export function scoredVersions(model: ModelRow): number {
    return (model.versions ?? []).filter(
        (version) => version.score !== null && version.score !== undefined,
    ).length;
}

export function deployedModel(model: ModelRow): boolean {
    return model.deployment.state !== "not_deployed";
}

export function connected(model: ModelRow): boolean {
    return (model.key_count ?? 0) > 0;
}

export function stepsOf(models: ModelRow[], datasets: number): Step[] {
    const latest = newest(models);
    const modelHref = (tab: ModelTab) => (latest ? modelPageHref(latest.key, tab) : "/models/new");
    return [
        {
            id: "data",
            title: "Add data",
            action: "Add data",
            href: "/data?add=1",
            done: datasets > 0,
        },
        {
            id: "model",
            title: "Add a model",
            action: "Add model",
            href: "/models/new",
            done: models.length > 0,
        },
        {
            id: "train",
            title: "Train",
            action: "Train",
            href: latest ? `${modelPageHref(latest.key)}/train` : "/models/new",
            done: models.some(trained),
        },
        {
            id: "evaluate",
            title: "Evaluate",
            action: "Open Evaluation",
            href: modelHref("evaluation"),
            done: models.some((model) => scoredVersions(model) > 0),
        },
        {
            id: "deploy",
            title: "Deploy",
            action: "Deploy",
            href: modelHref("overview"),
            done: models.some(deployedModel),
        },
        {
            id: "connect",
            title: "Connect an app",
            action: "Create a key",
            href: modelHref("api"),
            done: models.some(connected),
        },
    ];
}
