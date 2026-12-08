import { IconExternalLink } from "@tabler/icons-react";
import { Badge, InfoTip, Link } from "obp-ui";
import type { ReactNode } from "react";
import type { CatalogEntry, CatalogResponse } from "~/api/client";
import { PoolLink } from "~/components/PoolLink";
import { StatusText, type Tone } from "~/components/models/StatusText";
import { bytes } from "~/lib/time";
import { discoverHref } from "./Discover";
import { TIERS, licenceOf, licenceUseLabel } from "./DiscoverFilters";
import { contextText, parameters, releasedText } from "./discoverColumns";
import { FormatHelp, formatName, formatUse, scheme, schemes } from "./formats";
import { TRAIN_MEMORY_INFO, leastTrainMemory, trainText } from "./runsHere";

const DOWNLOADS = new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
});

const USE_TONES: Record<CatalogEntry["license_use"], Tone> = {
    commercial: "success",
    restricted: "warning",
    "non-commercial": "destructive",
    unknown: "neutral",
};

type Variant = CatalogEntry["variants"][number];

type Attribute = {
    id: string;
    label: string;
    info?: ReactNode;
    key: (entry: CatalogEntry) => string;
    render?: (entry: CatalogEntry, entries: CatalogEntry[]) => ReactNode;
    amount?: (entry: CatalogEntry) => number;
    formatDelta?: (amount: number) => string;
    better?: "lower" | "higher";
};

type Group = { id: string; title: string; attributes: Attribute[] };

function tierLabel(entry: CatalogEntry): string {
    return TIERS.find((tier) => tier.value === entry.tier)?.label ?? entry.tier;
}

function smallestAcross(
    entries: CatalogEntry[],
    value: (variant: Variant) => number,
): number | undefined {
    const minima = entries.map((entry) => Math.min(...entry.variants.map(value)));
    return new Set(minima).size > 1 ? Math.min(...minima) : undefined;
}

function VariantList({
    entry,
    value,
    best,
    bestLabel,
}: {
    entry: CatalogEntry;
    value: (variant: Variant) => number;
    best?: number;
    bestLabel: string;
}) {
    return (
        <ul className="flex flex-col gap-1">
            {entry.variants.map((variant) => (
                <li
                    key={variant.id}
                    className="flex flex-wrap items-center justify-between gap-x-2"
                >
                    <span className="min-w-0 truncate text-muted-foreground">
                        {scheme(variant)}
                    </span>
                    <span className="ml-auto flex items-center gap-1.5 tabular-nums">
                        {best !== undefined && value(variant) === best && (
                            <Badge variant="accent">{bestLabel}</Badge>
                        )}
                        {bytes(value(variant))}
                    </span>
                </li>
            ))}
        </ul>
    );
}

function FormatList({ entry }: { entry: CatalogEntry }) {
    return (
        <ul className="flex flex-col gap-1">
            {entry.variants.map((variant) => (
                <li
                    key={variant.id}
                    className="flex flex-wrap items-center justify-between gap-x-2"
                >
                    <span className="min-w-0 truncate">{formatName(variant)}</span>
                    <span className="ml-auto text-muted-foreground">{formatUse(variant)}</span>
                </li>
            ))}
        </ul>
    );
}

function sizedVariants(entry: CatalogEntry, value: (variant: Variant) => number): string {
    return entry.variants
        .map((variant) => `${formatName(variant)}:${bytes(value(variant))}`)
        .join("|");
}

const needed = (variant: Variant) => variant.fit.needed_bytes;

function TrainFigure({ entry, pool }: { entry: CatalogEntry; pool: string }) {
    const least = leastTrainMemory(entry);
    if (least === null) {
        return <span className="text-muted-foreground">Serve only</span>;
    }
    const here = entry.variants.some((variant) => variant.train_fit.level === "fits");
    return (
        <div className="flex flex-col">
            <span className="tabular-nums">{trainText(least)}</span>
            {here && (
                <span className="text-muted-foreground">
                    {"Trains on "}
                    <PoolLink name={pool} />
                </span>
            )}
        </div>
    );
}

const download = (variant: Variant) => variant.size_bytes;

const smallest = (value: (variant: Variant) => number) => (entry: CatalogEntry) =>
    Math.min(...entry.variants.map(value));

export function groups(catalog: CatalogResponse, pool?: string): Group[] {
    const names = new Map(catalog.entries.map((entry) => [entry.id, entry]));
    return [
        {
            id: "hardware",
            title: "Size and hardware",
            attributes: [
                {
                    id: "parameters",
                    label: "Parameters",
                    key: (entry) => `${parameters(entry)} ${entry.tier}`,
                    amount: (entry) => entry.params_b,
                    formatDelta: (amount) => `${amount.toFixed(1)}B`,
                    render: (entry) => (
                        <div className="flex flex-col">
                            <span className="tabular-nums">{parameters(entry)}</span>
                            <span className="text-muted-foreground">{`Size ${tierLabel(entry)}`}</span>
                        </div>
                    ),
                },
                {
                    id: "formats",
                    label: "Formats",
                    info: <FormatHelp />,
                    key: (entry) => schemes(entry).join(" · "),
                    render: (entry) => <FormatList entry={entry} />,
                },
                {
                    id: "memory",
                    label: "Memory to run",
                    key: (entry) => sizedVariants(entry, needed),
                    amount: smallest(needed),
                    formatDelta: bytes,
                    better: "lower",
                    render: (entry, entries) => (
                        <VariantList
                            entry={entry}
                            value={needed}
                            best={smallestAcross(entries, needed)}
                            bestLabel="Least"
                        />
                    ),
                },
                {
                    id: "train",
                    label: "Memory to train",
                    info: TRAIN_MEMORY_INFO,
                    key: (entry) => trainText(leastTrainMemory(entry)),
                    amount: (entry) => leastTrainMemory(entry)?.bytes ?? Number.POSITIVE_INFINITY,
                    formatDelta: bytes,
                    better: "lower",
                    render: (entry) => <TrainFigure entry={entry} pool={catalog.pool} />,
                },
                {
                    id: "download",
                    label: "Download size",
                    key: (entry) => sizedVariants(entry, download),
                    amount: smallest(download),
                    formatDelta: bytes,
                    better: "lower",
                    render: (entry, entries) => (
                        <VariantList
                            entry={entry}
                            value={download}
                            best={smallestAcross(entries, download)}
                            bestLabel="Smallest"
                        />
                    ),
                },
                {
                    id: "runtimes",
                    label: "Engines",
                    key: (entry) =>
                        [...new Set(entry.variants.flatMap((variant) => variant.runtimes))]
                            .sort()
                            .join(", "),
                },
            ],
        },
        {
            id: "licence",
            title: "Licence and access",
            attributes: [
                {
                    id: "licence",
                    label: "Licence",
                    key: (entry) => licenceOf(entry),
                    render: (entry) =>
                        entry.license_url ? (
                            <a
                                href={entry.license_url}
                                target="_blank"
                                rel="noreferrer"
                                className="text-primary hover:underline"
                            >
                                {licenceOf(entry)}
                                <IconExternalLink
                                    aria-hidden="true"
                                    className="ml-1 inline size-3.5 align-[-2px]"
                                />
                            </a>
                        ) : (
                            licenceOf(entry)
                        ),
                },
                {
                    id: "use",
                    label: "Commercial use",
                    key: (entry) => licenceUseLabel(entry.license_use),
                    render: (entry) => (
                        <span className="inline-flex items-center gap-1.5">
                            <StatusText tone={USE_TONES[entry.license_use]}>
                                {licenceUseLabel(entry.license_use)}
                            </StatusText>
                            {entry.license_summary && (
                                <InfoTip label={`Licence terms for ${entry.name}`}>
                                    {entry.license_summary}
                                </InfoTip>
                            )}
                        </span>
                    ),
                },
                {
                    id: "access",
                    label: "Access",
                    key: (entry) =>
                        entry.gated ? "Needs access from the publisher" : "Open access",
                },
            ],
        },
        {
            id: "capabilities",
            title: "Capabilities",
            attributes: [
                {
                    id: "tasks",
                    label: "Tasks",
                    key: (entry) => [...entry.capabilities].sort().join(", "),
                    render: (entry) => entry.capabilities.join(", "),
                },
                {
                    id: "context",
                    label: "Context",
                    key: (entry) => String(entry.context_tokens ?? ""),
                    amount: (entry) => entry.context_tokens ?? 0,
                    formatDelta: (amount) => `${Math.round(amount / 1024)}K tokens`,
                    better: "higher",
                    render: (entry) => (
                        <span className="tabular-nums">
                            {contextText(entry) ? `${contextText(entry)} tokens` : "Unknown"}
                        </span>
                    ),
                },
                {
                    id: "released",
                    label: "Released",
                    key: (entry) => entry.released ?? "",
                    render: (entry) => releasedText(entry) ?? "Unknown",
                },
                {
                    id: "architecture",
                    label: "Architecture",
                    key: (entry) => `${entry.architecture}${entry.moe ? " MoE" : ""}`,
                    render: (entry) => (
                        <span className="font-mono">{`${entry.architecture}${entry.moe ? " · MoE" : ""}`}</span>
                    ),
                },
                {
                    id: "generation",
                    label: "Generation",
                    key: (entry) =>
                        `${entry.generation} ${entry.superseded_by ? "superseded" : "latest"}`,
                    render: (entry) => {
                        const newer = entry.superseded_by
                            ? names.get(entry.superseded_by)
                            : undefined;
                        return (
                            <div className="flex flex-col">
                                <span>{entry.generation || "–"}</span>
                                {entry.superseded_by ? (
                                    <span className="text-muted-foreground">
                                        Newer version:{" "}
                                        {newer ? (
                                            <Link href={discoverHref(newer, pool)}>
                                                {newer.name}
                                            </Link>
                                        ) : (
                                            entry.superseded_by
                                        )}
                                    </span>
                                ) : (
                                    <span className="text-muted-foreground">
                                        Latest in the catalogue
                                    </span>
                                )}
                            </div>
                        );
                    },
                },
            ],
        },
        {
            id: "popularity",
            title: "Popularity",
            attributes: [
                {
                    id: "downloads",
                    label: "Downloads",
                    key: (entry) => DOWNLOADS.format(entry.popularity),
                    amount: (entry) => entry.popularity,
                    formatDelta: (amount) => DOWNLOADS.format(amount),
                    render: (entry) => (
                        <span className="tabular-nums">{`${DOWNLOADS.format(entry.popularity)} on Hugging Face`}</span>
                    ),
                },
            ],
        },
    ];
}
