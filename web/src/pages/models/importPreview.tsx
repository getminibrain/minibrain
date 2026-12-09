import { IconCheck } from "@tabler/icons-react";
import { Badge, Link, cn } from "obp-ui";
import type { ReactNode } from "react";
import type { CatalogEntry, FitInfo, ImportCheck, TrainFitInfo } from "~/api/client";
import { useCatalog } from "~/api/queries";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { StatusText } from "~/components/models/StatusText";
import { SETTINGS_PATHS, settingsHref } from "~/lib/settingsPaths";
import { bytes } from "~/lib/time";
import { Licence } from "./AddModelSummary";
import { Checklist, HubResult, type SourcePlan } from "./BaseSource";
import { catalogueOption, gigabytes } from "./baseOptions";
import { formatName, trainable } from "./formats";
import { KindIcon, type SourceKind } from "./importSources";

function Fact({
    label,
    wide = false,
    children,
}: {
    label: string;
    wide?: boolean;
    children: ReactNode;
}) {
    return (
        <div
            className={cn(
                "flex min-w-0 flex-col gap-0.5 bg-card px-3 py-2",
                wide && "sm:col-span-2",
            )}
        >
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="min-w-0">{children}</dd>
        </div>
    );
}

const UNKNOWN_SERVE = "Not checked: no machine has reported its memory yet";

const TRAIN_NOTE: Partial<Record<TrainFitInfo["level"], string>> = {
    unknown: "Training not checked: no trainer has reported yet",
    unsupported: "Serve only: quantized weights can't be fine-tuned",
};

function OnPool({ lead, pool, after }: { lead: string; pool: string; after?: string }) {
    return (
        <span>
            {lead}
            <PoolLink name={pool} />
            {after}
        </span>
    );
}

function Compute({ fit, train }: { fit?: FitInfo | null; train?: TrainFitInfo | null }) {
    const pool = useCatalog().data?.pool ?? "local";
    if (!fit && !train) {
        return <span className="text-muted-foreground">Not checked</span>;
    }
    const trainNote = train ? TRAIN_NOTE[train.level] : undefined;
    return (
        <span className="flex flex-col gap-1">
            {fit && fit.level === "unknown" && (
                <StatusText tone="neutral" className="whitespace-normal">
                    {UNKNOWN_SERVE}
                </StatusText>
            )}
            {fit && fit.level !== "unknown" && (
                <StatusText
                    tone={fit.level === "insufficient" ? "warning" : "success"}
                    className="whitespace-normal"
                >
                    {fit.level === "insufficient" ? (
                        <OnPool lead="Too large to serve on " pool={pool} />
                    ) : (
                        <OnPool
                            lead="Runs on "
                            pool={pool}
                            after={fit.level === "limited" ? ", with little room to spare" : ""}
                        />
                    )}
                </StatusText>
            )}
            {train && trainNote && (
                <StatusText tone="neutral" className="whitespace-normal">
                    {trainNote}
                </StatusText>
            )}
            {train && !trainNote && (
                <StatusText
                    tone={train.level === "fits" ? "success" : "warning"}
                    className="whitespace-normal"
                >
                    <OnPool
                        lead={train.level === "fits" ? "Trains on " : "Too large to train on "}
                        pool={pool}
                    />
                </StatusText>
            )}
        </span>
    );
}

export function sizeText(value: number): string {
    return value >= 1024 ** 3 ? `${gigabytes(value)} GB` : bytes(value);
}

export function diskShort(size: number, free: number | null | undefined): boolean {
    return free !== null && free !== undefined && size > free;
}

function Disk({
    size,
    free,
    installed,
}: {
    size: number;
    free: number | null | undefined;
    installed?: boolean;
}) {
    if (installed) {
        return <StatusText tone="success">Already on this install</StatusText>;
    }
    const need = sizeText(size);
    if (free === null || free === undefined) {
        return <span className="tabular-nums">{`Needs ${need}`}</span>;
    }
    if (diskShort(size, free)) {
        return (
            <StatusText tone="destructive" className="whitespace-normal tabular-nums">
                {`Needs ${need}, only ${sizeText(free)} free`}
            </StatusText>
        );
    }
    return (
        <span className="tabular-nums">
            {`Needs ${need} `}
            <span className="text-muted-foreground">{`of ${sizeText(free)} free`}</span>
        </span>
    );
}

function Preview({
    logo,
    name,
    caption,
    serveOnly,
    children,
}: {
    logo: ReactNode;
    name: string;
    caption: ReactNode;
    serveOnly: boolean;
    children: ReactNode;
}) {
    return (
        <section aria-label="Preview" className="flex flex-col rounded-lg border bg-card">
            <header className="flex items-center gap-3 border-b px-3 py-2.5">
                {logo}
                <span className="flex min-w-0 flex-1 flex-col">
                    <span className="flex min-w-0 items-center gap-2">
                        <span className="truncate font-semibold">{name}</span>
                        {serveOnly && (
                            <Badge variant="warning" className="shrink-0">
                                Serve only
                            </Badge>
                        )}
                    </span>
                    <span className="truncate text-sm text-muted-foreground">{caption}</span>
                </span>
            </header>
            <dl className="grid gap-px overflow-hidden rounded-b-lg bg-border sm:grid-cols-2">
                {children}
            </dl>
        </section>
    );
}

function CataloguePreview({
    entry,
    plan,
    free,
    accepted,
    onAccepted,
}: {
    entry: CatalogEntry;
    plan: SourcePlan;
    free: number | null | undefined;
    accepted: boolean;
    onAccepted: (accepted: boolean) => void;
}) {
    const variant = plan.variant;
    if (!variant) {
        return null;
    }
    const option = catalogueOption(entry, variant.id);
    return (
        <Preview
            logo={<PublisherLogo publisher={entry.provider} name={entry.name} />}
            name={entry.name}
            caption={
                <>
                    {"In the catalogue · "}
                    <span className="font-mono">{variant.repo}</span>
                </>
            }
            serveOnly={!trainable(variant)}
        >
            <Fact label="Files">
                <span className="tabular-nums">{`${variant.files} files · ${sizeText(variant.size_bytes)}`}</span>
            </Fact>
            <Fact label="Format">{formatName(variant)}</Fact>
            <Fact label="Pool">
                <Compute fit={variant.fit} train={variant.train_fit} />
            </Fact>
            <Fact label="Disk">
                <Disk
                    size={variant.size_bytes}
                    free={free}
                    installed={Boolean(plan.installedKey)}
                />
            </Fact>
            <Fact label="Licence" wide>
                <Licence
                    id="import-licence"
                    option={option}
                    plan={plan}
                    accepted={accepted}
                    onAccepted={onAccepted}
                />
            </Fact>
        </Preview>
    );
}

function PathPreview({
    kind,
    found,
    free,
}: { kind: SourceKind; found: ImportCheck; free: number | null | undefined }) {
    const size = found.size_bytes ?? 0;
    return (
        <Preview
            logo={
                <span className="flex size-8 shrink-0 items-center justify-center rounded-md border text-muted-foreground">
                    <KindIcon kind={kind} className="size-4" />
                </span>
            }
            name={found.name || "Imported model"}
            caption={
                found.match
                    ? `Matches ${found.match}: checked against its catalogue checksums`
                    : "Not in the catalogue: imports as not verified"
            }
            serveOnly={Boolean(found.quantized)}
        >
            <Fact label="Files">
                <span className="tabular-nums">{`${found.files} files · ${sizeText(size)}`}</span>
            </Fact>
            <Fact label="Format">
                {found.quantized
                    ? `Quantized · ${found.quantized.toUpperCase()}`
                    : `Safetensors${found.architecture ? ` · ${found.architecture}` : ""}`}
            </Fact>
            <Fact label="Licence">
                {found.license ? (
                    <span className="font-mono">{found.license}</span>
                ) : (
                    <span className="text-muted-foreground">Not stated in its README</span>
                )}
            </Fact>
            <Fact label="Pool">
                <Compute fit={found.fit} train={found.train_fit} />
            </Fact>
            <Fact label="Disk">
                <Disk size={size} free={free} />
            </Fact>
            <Fact label="Checks">
                <span className="inline-flex items-center gap-1.5">
                    <IconCheck aria-hidden="true" className="size-4 text-success" />
                    {`All ${found.checks?.length ?? 0} passed`}
                </span>
            </Fact>
        </Preview>
    );
}

type Problem = { title: string; detail?: string | null; action?: ReactNode };

function problemOf(kind: SourceKind, found: ImportCheck): Problem {
    const detail = found.problem;
    switch (found.problem_kind) {
        case "not_found":
            return {
                title: "Nothing found at this path",
                detail,
                action:
                    kind === "s3"
                        ? "Check the bucket name and prefix."
                        : "Check the spelling, and that the folder is on the minibrain server, not this computer.",
            };
        case "no_access":
            return {
                title: "No access",
                detail,
                action:
                    kind === "s3" ? (
                        <>
                            {"Pick a connection with read access, or add one in "}
                            <Link
                                href={SETTINGS_PATHS.connections}
                                className="text-primary hover:underline"
                            >
                                Settings, Connections
                            </Link>
                            .
                        </>
                    ) : (
                        "The minibrain server's user must be able to read this folder."
                    ),
            };
        case "policy":
            return {
                title: "Blocked by policy",
                detail,
                action: (
                    <>
                        {"An admin can change it in "}
                        <Link href={SETTINGS_PATHS.models} className="text-primary hover:underline">
                            Settings, Models
                        </Link>
                        .
                    </>
                ),
            };
        case "invalid":
            return {
                title: "Not a model minibrain can import",
                detail: found.checks?.length ? null : detail,
                action: found.checks?.length
                    ? "Point at a folder with config.json, tokenizer files and .safetensors weights."
                    : null,
            };
        default:
            return { title: "Couldn't read it", detail };
    }
}

export function ProblemBox({ problem, children }: { problem: Problem; children?: ReactNode }) {
    return (
        <div role="alert" className="flex flex-col gap-1 rounded-lg border px-3 py-2.5">
            <StatusText tone="destructive" className="font-medium whitespace-normal">
                {problem.title}
            </StatusText>
            {problem.detail && <p className="pl-3 break-words">{problem.detail}</p>}
            {children}
            {problem.action && <p className="pl-3 text-muted-foreground">{problem.action}</p>}
        </div>
    );
}

export function Result({
    kind,
    plan,
    hubAdd,
    free,
    accepted,
    onAccepted,
}: {
    kind: SourceKind;
    plan: SourcePlan;
    hubAdd: boolean;
    free: number | null | undefined;
    accepted: boolean;
    onAccepted: (accepted: boolean) => void;
}) {
    const { target } = plan;
    if (target.kind === "catalogue") {
        if (plan.blocked) {
            return (
                <ProblemBox
                    problem={{
                        title: "Can't download it",
                        detail: plan.blocked,
                        action: "Copy its files to a server folder or a bucket and import them from there.",
                    }}
                />
            );
        }
        return (
            <CataloguePreview
                entry={target.entry}
                plan={plan}
                free={free}
                accepted={accepted}
                onAccepted={onAccepted}
            />
        );
    }
    if (target.kind === "hub") {
        return hubAdd ? (
            <HubResult repo={target.repo} />
        ) : (
            <ProblemBox
                problem={{
                    title: "Blocked by policy",
                    detail: `${target.repo} is not in the catalogue, and the Model sources policy allows catalogue models only.`,
                    action: (
                        <>
                            {
                                "Import its files from a server folder or a bucket, or ask an admin to change it in "
                            }
                            <Link
                                href={settingsHref(SETTINGS_PATHS.models, "model-sources")}
                                className="text-primary hover:underline"
                            >
                                Settings, Models
                            </Link>
                            .
                        </>
                    ),
                }}
            />
        );
    }
    if (target.kind !== "path") {
        return null;
    }
    if (plan.checking || !plan.found) {
        return (
            <p aria-live="polite" className="text-muted-foreground">
                Reading the files…
            </p>
        );
    }
    const { found } = plan;
    if (!found.ok) {
        const failed = (found.checks ?? []).filter((check) => !check.ok);
        return (
            <ProblemBox problem={problemOf(kind, found)}>
                {failed.length > 0 && (
                    <div className="-mx-3">
                        <Checklist checks={failed} />
                    </div>
                )}
            </ProblemBox>
        );
    }
    return <PathPreview kind={kind} found={found} free={free} />;
}
