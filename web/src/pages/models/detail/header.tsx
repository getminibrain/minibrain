import {
    Link,
    StatusDot,
    type StatusDotState,
    TabNav,
    Tooltip,
    TooltipContent,
    TooltipTrigger,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import type { BaseModelDetail, ModelDetail, ModelRow } from "~/api/client";
import { type Crumb, PageHeader } from "~/components/PageHeader";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { DataSentMark } from "~/components/models/DataSent";
import type { Tone } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { modelPageHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { LOADING, unloadedDetail, unloadedText } from "~/lib/onDemand";
import { beingDeleted, busyTearingDown, setDeployed } from "~/lib/teardown";
import type { Confirmation } from "../dialogs";
import { TAB_LABELS, tabsFor } from "./tabs";

export function modelCrumbs(row: ModelRow, more: Crumb[] = []): Crumb[] {
    return [
        { label: "Models", href: modelsHref() },
        { label: row.name, href: more.length > 0 ? modelPageHref(row.key) : undefined },
        ...more,
    ];
}

export function isDeployed(row: ModelRow): boolean {
    return row.deployment.state !== "not_deployed";
}

export function nextVersion(row: ModelRow): number {
    const highest = Math.max(0, ...(row.versions ?? []).map((version) => version.number + 1));
    return Math.max(highest, row.next_version ?? 0);
}

export function baseNameOf(rows: ModelRow[] | undefined, key: string | null | undefined): string {
    return rows?.find((item) => item.key === key)?.name ?? key ?? "";
}

export function ModelAvatar({ row, size = "md" }: { row: ModelRow; size?: "sm" | "md" | "lg" }) {
    return (
        <PublisherLogo
            publisher={row.kind === "base" ? row.publisher : null}
            name={row.name}
            size={size}
            custom={row.kind === "custom"}
            avatar={row.avatar}
        />
    );
}

type Shown = {
    tone: Tone;
    state: StatusDotState;
    label: string;
    href?: string;
    pool?: string;
    joiner?: string;
    tip?: string;
};

function deploymentShown(row: ModelRow): Shown {
    const version =
        row.kind === "custom" && row.current_version !== null ? ` v${row.current_version}` : "";
    const job = row.teardown?.jobs?.[0];
    const jobLink = job ? `/jobs/${job}` : undefined;
    const pool = row.deployment.pool ?? undefined;
    const failure = row.deployment.failure;
    switch (row.deployment.state) {
        case "running":
            return {
                tone: "success",
                state: "live",
                label: version ? `Deployed ·${version}` : "Deployed",
                pool,
                joiner: " on ",
            };
        case "starting":
            if (row.deployment.waiting_for) {
                return {
                    tone: "warning",
                    state: "queued",
                    label: row.deployment.waiting_for.label,
                    tip: row.deployment.waiting_for.fix,
                };
            }
            if (failure) {
                return {
                    tone: "warning",
                    state: "working",
                    label: `Restarting after a failure · ${failure.label}`,
                    href: modelPageHref(row.key, "monitoring"),
                };
            }
            return row.deployment.waiting
                ? {
                      tone: "warning",
                      state: "queued",
                      label: "Waiting for a machine",
                      pool,
                      joiner: " in ",
                  }
                : {
                      tone: "info",
                      state: "working",
                      label: `${row.deployment.loading ? LOADING : "Deploying"}${version}`,
                      pool,
                      joiner: " on ",
                  };
        case "unloaded":
            return {
                tone: "neutral",
                state: "ready",
                label: unloadedText(row),
                tip: unloadedDetail(row),
            };
        case "unhealthy":
            return {
                tone: "destructive",
                state: "failed",
                label: failure ? `Down · ${failure.label}` : "Down",
                href: modelPageHref(row.key, "monitoring"),
            };
        case "stopping":
            return { tone: "info", state: "working", label: "Undeploying…", href: jobLink };
        case "stop_failed":
            return {
                tone: "destructive",
                state: "failed",
                label: "Undeploy failed",
                href: jobLink,
            };
        default:
            return { tone: "neutral", state: "stopped", label: "Not deployed" };
    }
}

export function DeploymentStatus({ row, brief = false }: { row: ModelRow; brief?: boolean }) {
    const shown = deploymentShown(row);
    const words = (
        <span>
            {shown.label}
            {shown.pool && (
                <>
                    {shown.joiner}
                    <PoolLink name={shown.pool} />
                </>
            )}
            {!brief && shown.pool && row.deployment.moving_to && (
                <>
                    {" · moving to "}
                    <PoolLink name={row.deployment.moving_to} />
                </>
            )}
            {!brief && shown.pool && (row.deployment.replicas ?? 1) > 1 && (
                <span className="tabular-nums">{` · ${row.deployment.replicas} replicas`}</span>
            )}
        </span>
    );
    const text = (
        <span
            className={cn(
                "inline-flex items-center gap-1.5",
                shown.tone === "destructive"
                    ? "text-destructive"
                    : shown.tone === "neutral"
                      ? "text-muted-foreground"
                      : undefined,
            )}
        >
            <StatusDot
                state={shown.state}
                tone={shown.tone === "neutral" ? undefined : shown.tone}
                detail={shown.tip}
            />
            {shown.tip ? (
                <Tooltip>
                    <TooltipTrigger asChild>
                        <button type="button" className="rounded-sm text-left">
                            {words}
                        </button>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-sm whitespace-normal">
                        {shown.tip}
                    </TooltipContent>
                </Tooltip>
            ) : (
                words
            )}
        </span>
    );
    return shown.href ? (
        <Link href={shown.href} className="inline-flex align-top text-inherit hover:underline">
            {text}
        </Link>
    ) : (
        text
    );
}

export function versionCrumbs(row: ModelRow, number: number): Crumb[] {
    return modelCrumbs(row, [
        { label: "Versions", href: modelPageHref(row.key, "versions") },
        { label: `v${number}` },
    ]);
}

export function ModelHeader({
    row,
    version,
    status,
    actions,
}: {
    row: ModelRow;
    version?: number;
    status: ReactNode;
    actions: ReactNode;
}) {
    return (
        <PageHeader
            icon={<ModelAvatar row={row} size="lg" />}
            title={version === undefined ? row.name : `${row.name} · v${version}`}
            crumbs={version === undefined ? modelCrumbs(row) : versionCrumbs(row, version)}
            subline={status}
            badge={
                row.data_sent && row.data_sent.length > 0 ? (
                    <DataSentMark sent={row.data_sent} />
                ) : undefined
            }
            actions={actions}
        />
    );
}

export function ModelTabs({ row }: { row: ModelRow }) {
    const can = useCan();
    return (
        <TabNav
            label={`${row.name} pages`}
            tabs={tabsFor(row, can.build).map((item) => ({
                href: modelPageHref(row.key, item),
                label: TAB_LABELS[item],
            }))}
        />
    );
}

function rolloutBlock(row: ModelRow): string | null {
    if (busyTearingDown(row)) {
        return row.teardown?.label ?? "A rollout is running.";
    }
    const starting = row.deployment.state === "starting" && !row.deployment.waiting;
    if (starting || row.deployment.state === "stopping") {
        const shown = deploymentShown(row);
        return `${shown.label.replace("…", "")}${shown.pool ? `${shown.joiner}${shown.pool}` : ""}: wait for it to finish.`;
    }
    return null;
}

const TRANSFER_VERBS: Record<string, string> = { downloading: "download", importing: "import" };

function baseBlock(row: ModelRow, base: BaseModelDetail | undefined): string | null {
    if (!base || base.availability.state === "available") {
        return null;
    }
    const verb = TRANSFER_VERBS[base.availability.state];
    if (verb) {
        return `Waits for ${base.name} to ${verb}.`;
    }
    return row.health ? `${row.health.label}.` : `${base.name} is not on this install.`;
}

export const NO_DATA_BLOCK = "Add training data first: training needs examples.";

export function needsData(
    row: ModelRow,
    detail: ModelDetail | undefined,
    base?: BaseModelDetail,
): boolean {
    return trainBlock(row, detail, base) === NO_DATA_BLOCK && !beingDeleted(row);
}

export function trainBlock(
    row: ModelRow,
    detail: ModelDetail | undefined,
    base?: BaseModelDetail,
): string | null {
    const serveOnly = detail?.serve_only ?? row.serve_only;
    if (serveOnly) {
        return serveOnly.reason;
    }
    const waiting = baseBlock(row, base);
    if (waiting) {
        return waiting;
    }
    if (detail && !detail.dataset_version) {
        return NO_DATA_BLOCK;
    }
    if (detail?.dataset_version?.too_few_rows) {
        return detail.dataset_version.too_few_rows;
    }
    if (beingDeleted(row)) {
        return "It is being deleted.";
    }
    return null;
}

export function deployBlock(row: ModelRow, base: BaseModelDetail | undefined): string | null {
    const rollout = rolloutBlock(row);
    if (rollout) {
        return rollout;
    }
    if (row.kind === "base" && base && base.availability.state !== "available") {
        return "Its weights are not ready yet.";
    }
    const waiting = row.kind === "custom" ? baseBlock(row, base) : null;
    if (waiting) {
        return waiting;
    }
    if (row.health) {
        return row.health.label;
    }
    return null;
}

export function deployConfirmation(
    row: ModelRow,
    deployed: boolean,
    after: () => Promise<unknown>,
): Confirmation {
    const answeredBy =
        row.kind === "custom" && row.current_version !== null
            ? `, answered by v${row.current_version}`
            : "";
    return {
        title: deployed ? `Undeploy ${row.name}?` : `Deploy ${row.name}?`,
        description: deployed ? (
            <p>{`Apps calling ${row.key} get errors at once. Its ${row.kind === "base" ? "files" : "versions"} and keys stay.`}</p>
        ) : (
            <p>
                It becomes callable as <span className="font-mono">{row.key}</span>
                {answeredBy}.
            </p>
        ),
        confirmLabel: deployed ? `Undeploy ${row.name}` : `Deploy ${row.name}`,
        destructive: deployed,
        run: () => setDeployed(row, !deployed).then(after),
    };
}
