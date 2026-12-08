import {
    IconAlertCircle,
    IconCircleCheck,
    IconCircleDashed,
    IconLoader2,
    type TablerIcon,
} from "@tabler/icons-react";
import { Link, Tooltip, TooltipContent, TooltipTrigger, cn } from "obp-ui";
import type { ReactElement, ReactNode } from "react";
import type { BaseModelDetail, ModelDetail, ModelRow } from "~/api/client";
import { CopyButton } from "~/components/CopyButton";
import { type Crumb, PageHeader } from "~/components/PageHeader";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { DataSentMark } from "~/components/models/DataSent";
import { StatusText, type Tone, percentOf } from "~/components/models/StatusText";
import { jobHref, modelPageHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { beingDeleted, busyTearingDown, setDeployed } from "~/lib/teardown";
import type { Confirmation } from "../dialogs";
import { type StatusLine, baseTransferLine, variantLine } from "../list/model";
import { parametersText } from "./facts";

type Fact = ReactElement | null | false;

function InlineFacts({ items }: { items: Fact[] }) {
    const shown = items.filter((item): item is ReactElement => Boolean(item));
    return (
        <span className="block overflow-x-clip">
            <span className="-ml-5 flex flex-wrap items-center gap-y-1 tabular-nums">
                {shown.map((item) => (
                    <span key={item.key} className="flex min-w-0 items-center">
                        <span aria-hidden="true" className="w-5 shrink-0 text-center text-faint">
                            ·
                        </span>
                        {item}
                    </span>
                ))}
            </span>
        </span>
    );
}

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

function trimmed(text: string): string {
    return text.trim().replace(/\.$/, "");
}

export function baseNameOf(rows: ModelRow[] | undefined, key: string | null | undefined): string {
    return rows?.find((item) => item.key === key)?.name ?? key ?? "";
}

function subtitleOf(row: ModelRow, base: BaseModelDetail | undefined): string {
    if (row.kind === "custom") {
        return row.description ? trimmed(row.description) : "";
    }
    return [
        row.description ? trimmed(row.description) : null,
        base?.publisher ?? row.publisher,
        base?.parameters ? `${parametersText(base.parameters)} parameters` : null,
        base?.license_name ?? base?.license,
    ]
        .filter(Boolean)
        .join(" · ");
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
                label: version ? `Deployed ·${version}` : "Deployed",
                pool,
                joiner: " on ",
            };
        case "starting":
            if (row.deployment.waiting_for) {
                return {
                    tone: "warning",
                    label: row.deployment.waiting_for.label,
                    tip: row.deployment.waiting_for.fix,
                };
            }
            if (failure) {
                return {
                    tone: "warning",
                    label: `Restarting after a failure · ${failure.label}`,
                    href: modelPageHref(row.key, "monitoring"),
                };
            }
            return row.deployment.waiting
                ? { tone: "warning", label: "Waiting for a machine", pool, joiner: " in " }
                : { tone: "info", label: `Deploying${version}`, pool, joiner: " on " };
        case "unhealthy":
            return {
                tone: "destructive",
                label: failure ? `Down · ${failure.label}` : "Down",
                href: modelPageHref(row.key, "monitoring"),
            };
        case "stopping":
            return { tone: "info", label: "Undeploying…", href: jobLink };
        case "stop_failed":
            return { tone: "destructive", label: "Undeploy failed", href: jobLink };
        default:
            return { tone: "neutral", label: "Not deployed" };
    }
}

const STATUS_ICONS: Record<Tone, { icon: TablerIcon; className: string }> = {
    success: { icon: IconCircleCheck, className: "text-success" },
    info: { icon: IconLoader2, className: "animate-spin text-info motion-reduce:animate-none" },
    warning: { icon: IconAlertCircle, className: "text-warning" },
    destructive: { icon: IconAlertCircle, className: "text-destructive" },
    neutral: { icon: IconCircleDashed, className: "text-muted-foreground" },
};

export function DeploymentStatus({ row, brief = false }: { row: ModelRow; brief?: boolean }) {
    const shown = deploymentShown(row);
    const { icon: Icon, className } = STATUS_ICONS[shown.tone];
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
            <Icon aria-hidden="true" className={cn("size-4 shrink-0", className)} />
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
        </span>
    );
    if (shown.tip) {
        return (
            <Tooltip>
                <TooltipTrigger asChild>
                    <button type="button" className="inline-flex rounded-sm text-left align-top">
                        {text}
                    </button>
                </TooltipTrigger>
                <TooltipContent className="max-w-sm whitespace-normal">{shown.tip}</TooltipContent>
            </Tooltip>
        );
    }
    return shown.href ? (
        <Link href={shown.href} className="inline-flex align-top text-inherit hover:underline">
            {text}
        </Link>
    ) : (
        text
    );
}

function workLine(row: ModelRow, base: BaseModelDetail | undefined): StatusLine | null {
    const line =
        row.kind === "base"
            ? variantLine(row)
            : baseTransferLine(row, base?.name ?? "its base model");
    return line?.kind === "transfer" ? line : null;
}

export function ModelWork({
    row,
    base,
    versions,
}: {
    row: ModelRow;
    base: BaseModelDetail | undefined;
    versions: ReactNode;
}) {
    const line = workLine(row, base);
    if (!line) {
        return versions;
    }
    const text = (
        <StatusText
            tone="info"
            active={!line.waiting}
            waiting={line.waiting}
            progress={percentOf(line.progress)}
            className="max-w-full min-w-0"
        >
            <span className="truncate tabular-nums">{line.text}</span>
        </StatusText>
    );
    return line.job ? (
        <Link
            href={jobHref(line.job)}
            title={line.text}
            className="flex min-w-0 text-inherit hover:underline"
        >
            {text}
        </Link>
    ) : (
        text
    );
}

export function ModelHeader({
    row,
    base,
    actions,
}: {
    row: ModelRow;
    base: BaseModelDetail | undefined;
    actions: ReactNode;
}) {
    const description = subtitleOf(row, base);
    return (
        <PageHeader
            icon={<ModelAvatar row={row} size="lg" />}
            title={row.name}
            crumbs={modelCrumbs(row)}
            badge={<DeploymentStatus row={row} />}
            caption={
                <InlineFacts
                    items={[
                        <span key="key" className="flex items-center gap-1">
                            <span className="font-mono text-sm text-foreground">{row.key}</span>
                            <span className="-my-1.5">
                                <CopyButton value={row.key} label="Copy API name" />
                            </span>
                        </span>,
                        description ? <span key="description">{description}</span> : null,
                        row.data_sent && row.data_sent.length > 0 ? (
                            <DataSentMark key="sent" sent={row.data_sent} />
                        ) : null,
                    ]}
                />
            }
            actions={actions}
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
        return "Add training data first: training needs examples.";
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
