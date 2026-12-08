import { IconArrowRight, IconDownload, IconExternalLink } from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import {
    Badge,
    Busy,
    Button,
    InfoTip,
    Link,
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
    Skeleton,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    Tip,
    cn,
} from "obp-ui";
import {
    type MouseEvent,
    type ReactNode,
    useCallback,
    useEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type { CatalogEntry, CatalogResponse, CatalogVariantInfo } from "~/api/client";
import { useCatalog } from "~/api/queries";
import { ErrorState, SectionError } from "~/components/ErrorState";
import { PoolLink } from "~/components/PoolLink";
import { PublisherLogo } from "~/components/PublisherLogo";
import { SkeletonBar } from "~/components/Skeletons";
import { StatusText } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { modelPageHref } from "~/lib/modelLinks";
import { type ModelsSearch, discoverModelHref, searchString } from "~/lib/modelsSearch";
import { bytes } from "~/lib/time";
import { engineLabel } from "~/pages/infrastructure/activity";
import { TIERS, licenceUseLabel } from "./DiscoverFilters";
import {
    AccessSteps,
    type Actions,
    CatalogueDownloadAction,
    EntryAction,
    offlineReason,
} from "./discoverActions";
import {
    AddedStatus,
    CONTEXT_INFO,
    memoryNeeded,
    parameters,
    releasedText,
} from "./discoverColumns";

import { useModelsRefresh } from "./dialogs";
import { FormatHelp, formatName } from "./formats";
import {
    RUN_MEMORY_INFO,
    TRAIN_MEMORY_INFO,
    leastTrainMemory,
    runnable,
    trainMemory,
    trainText,
} from "./runsHere";

const DEPTH = "discoverPanelDepth";
const ACCESS_ID = "discover-access";
const LINK = "text-primary hover:underline";

type Added = CatalogEntry["added"][number];

const DOWNLOADS = new Intl.NumberFormat(undefined, {
    notation: "compact",
    maximumFractionDigits: 1,
});

function depthOf(state: unknown): number {
    const value = (state as Record<string, unknown> | null | undefined)?.[DEPTH];
    return typeof value === "number" ? value : 0;
}

export function useDiscoverPanel(search: ModelsSearch, current: string | undefined) {
    const router = useRouter();
    const open = useCallback(
        (id: string) => {
            const depth = depthOf(router.history.location.state);
            const next = current === undefined ? 1 : depth > 0 ? depth + 1 : 0;
            router.history.push(discoverModelHref(id, search), next ? { [DEPTH]: next } : {});
        },
        [router, search, current],
    );
    const close = useCallback(() => {
        const depth = depthOf(router.history.location.state);
        if (depth > 0) {
            router.history.go(-depth);
            return;
        }
        router.history.replace(`/discover${searchString(search)}`);
    }, [router, search]);
    return { open, close };
}

function plainClick(event: MouseEvent<HTMLAnchorElement>): boolean {
    return (
        event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
    );
}

function external(href: string, text: string, className?: string) {
    return (
        <a href={href} target="_blank" rel="noreferrer" className={cn(LINK, className)}>
            {text}
            <IconExternalLink className="ml-0.5 inline size-3.5" />
        </a>
    );
}

function Block({
    title,
    caption,
    children,
}: {
    title: string;
    caption?: ReactNode;
    children: ReactNode;
}) {
    return (
        <section className="flex min-w-0 flex-col gap-3 border-t pt-panel-gap">
            <div className="flex flex-col gap-1">
                <h3 className="text-base font-medium">{title}</h3>
                {caption && <p className="text-sm text-muted-foreground">{caption}</p>}
            </div>
            {children}
        </section>
    );
}

type Spec = { label: string; value: ReactNode; tip?: string };

function Specs({ items }: { items: Spec[] }) {
    return (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
            {items.map((item) => (
                <div key={item.label} className="flex min-w-0 flex-col gap-0.5">
                    <dt className="flex items-center gap-1.5 text-sm text-muted-foreground">
                        {item.label}
                        {item.tip && (
                            <InfoTip label={`About ${item.label.toLowerCase()}`}>
                                {item.tip}
                            </InfoTip>
                        )}
                    </dt>
                    <dd className="break-words tabular-nums">{item.value}</dd>
                </div>
            ))}
        </dl>
    );
}

function trainNeeded(entry: CatalogEntry): string {
    const sizes = new Set(entry.variants.flatMap((variant) => trainMemory(variant)?.bytes ?? []));
    const least = trainText(leastTrainMemory(entry));
    return sizes.size > 1 ? `From ${least}` : least;
}

function engines(entry: CatalogEntry): string {
    const found = [...new Set(entry.variants.flatMap((variant) => variant.runtimes))];
    return found.map(engineLabel).join(", ");
}

function tierLabel(tier: string): string {
    return TIERS.find((item) => item.value === tier)?.label ?? tier;
}

function EntryLink({
    entry,
    hrefOf,
    onOpen,
}: {
    entry: CatalogEntry;
    hrefOf: (id: string) => string;
    onOpen: (id: string) => void;
}) {
    return (
        <Link
            href={hrefOf(entry.id)}
            className={LINK}
            onClick={(event) => {
                if (plainClick(event)) {
                    event.preventDefault();
                    onOpen(entry.id);
                }
            }}
        >
            {entry.name}
        </Link>
    );
}

function lineage(
    entry: CatalogEntry,
    catalog: CatalogResponse,
    link: (item: CatalogEntry) => ReactNode,
): Spec[] {
    const newer = catalog.entries.find((item) => item.id === entry.superseded_by);
    const older = catalog.entries.filter((item) => item.superseded_by === entry.id);
    const specs: Spec[] = [];
    if (newer) {
        specs.push({ label: "Newer version", value: link(newer) });
    }
    if (older.length > 0) {
        specs.push({
            label: "Replaces",
            value: (
                <span className="flex flex-wrap gap-x-3">
                    {older.map((item) => (
                        <span key={item.id}>{link(item)}</span>
                    ))}
                </span>
            ),
        });
    }
    return specs;
}

function About({
    entry,
    catalog,
    link,
}: {
    entry: CatalogEntry;
    catalog: CatalogResponse;
    link: (item: CatalogEntry) => ReactNode;
}) {
    const items: Spec[] = [
        { label: "Publisher", value: entry.provider },
        { label: "Parameters", value: parameters(entry) },
        { label: "Size", value: tierLabel(entry.tier) },
        {
            label: "Context",
            value: entry.context_tokens
                ? `${entry.context_tokens.toLocaleString()} tokens`
                : "Unknown",
            tip: CONTEXT_INFO,
        },
        { label: "Released", value: releasedText(entry) ?? "Unknown" },
        { label: "Architecture", value: `${entry.architecture} · generation ${entry.generation}` },
        { label: "Memory to run", value: memoryNeeded(entry) },
        {
            label: "Memory to train",
            value: trainNeeded(entry),
            tip: TRAIN_MEMORY_INFO,
        },
        { label: "Tasks", value: entry.capabilities.join(", ") },
        { label: "Engines", value: engines(entry) },
        { label: "Downloads", value: `${DOWNLOADS.format(entry.popularity)} on Hugging Face` },
        {
            label: "Repository",
            value: external(`${catalog.endpoint}/${entry.repo}`, entry.repo, "font-mono"),
        },
        ...(entry.origin === "hub" ? [{ label: "Origin", value: "Added from Hugging Face" }] : []),
        ...lineage(entry, catalog, link),
    ];
    return (
        <Block title="About">
            {entry.description && <p>{entry.description}</p>}
            {entry.recommendation && (
                <p className="text-muted-foreground">
                    <span className="text-foreground">Why recommended: </span>
                    {entry.recommendation}
                </p>
            )}
            <Specs items={items} />
        </Block>
    );
}

function addedFor(entry: CatalogEntry, variant: CatalogVariantInfo): Added | undefined {
    return entry.added.find((added) => added.variant_id === variant.id);
}

function TooLarge({ fit, pool }: { fit: CatalogVariantInfo["fit"]; pool: string }) {
    if (fit.level !== "insufficient") {
        return null;
    }
    return (
        <span className="text-sm whitespace-normal text-muted-foreground">
            {fit.per_gpu ? "Larger than any one GPU on " : "Too large for "}
            <PoolLink name={pool} />
        </span>
    );
}

function Fits({ fits, verb, pool }: { fits: boolean; verb: string; pool: string }) {
    if (!fits) {
        return null;
    }
    return (
        <StatusText tone="success" className="text-sm">
            <span>
                {`${verb} on `}
                <PoolLink name={pool} />
            </span>
        </StatusText>
    );
}

function Formats({
    entry,
    catalog,
    on,
}: {
    entry: CatalogEntry;
    catalog: CatalogResponse;
    on: Actions;
}) {
    const can = useCan();
    const downloadable = can.admin && on.online && !(entry.gated && !on.tokenConfigured);
    const pickable = can.admin && entry.variants.length > 1;
    return (
        <Block title="Formats">
            <div className="rounded-md border">
                <Table>
                    <TableHeader>
                        <TableRow className="hover:bg-transparent">
                            <TableHead>
                                <span className="flex items-center gap-1.5">
                                    Format
                                    <InfoTip label="About formats">
                                        <FormatHelp />
                                    </InfoTip>
                                </span>
                            </TableHead>
                            <TableHead>Download</TableHead>
                            <TableHead>
                                <span className="flex items-center gap-1.5">
                                    To run
                                    <InfoTip label="About memory to run">{RUN_MEMORY_INFO}</InfoTip>
                                </span>
                            </TableHead>
                            <TableHead>
                                <span className="flex items-center gap-1.5">
                                    To train
                                    <InfoTip label="About memory to train">
                                        {TRAIN_MEMORY_INFO}
                                    </InfoTip>
                                </span>
                            </TableHead>
                            {pickable && (
                                <TableHead>
                                    <span className="sr-only">Action</span>
                                </TableHead>
                            )}
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {entry.variants.map((variant) => {
                            const added = addedFor(entry, variant);
                            const installed = added?.availability.state === "available";
                            const moving = added?.availability.state === "downloading";
                            const train = trainMemory(variant);
                            return (
                                <TableRow key={variant.id} className="hover:bg-transparent">
                                    <TableCell className="align-top">
                                        <span className="flex flex-col gap-0.5">
                                            {formatName(variant)}
                                            <span className="text-sm whitespace-normal text-muted-foreground">
                                                {variant.runtimes.map(engineLabel).join(", ")}
                                            </span>
                                            <AddedStatus added={added ? [added] : []} />
                                        </span>
                                    </TableCell>
                                    <TableCell className="align-top">
                                        {bytes(variant.size_bytes)}
                                    </TableCell>
                                    <TableCell className="align-top">
                                        <span className="flex flex-col gap-0.5">
                                            {bytes(variant.fit.needed_bytes)}
                                            <Fits
                                                fits={runnable(variant.fit.level)}
                                                verb="Runs"
                                                pool={catalog.pool}
                                            />
                                            <TooLarge fit={variant.fit} pool={catalog.pool} />
                                        </span>
                                    </TableCell>
                                    <TableCell className="align-top">
                                        {train === null ? (
                                            <span className="text-muted-foreground">
                                                Serve only
                                            </span>
                                        ) : (
                                            <span className="flex flex-col gap-0.5">
                                                {trainText(train)}
                                                <Fits
                                                    fits={variant.train_fit.level === "fits"}
                                                    verb="Trains"
                                                    pool={catalog.pool}
                                                />
                                            </span>
                                        )}
                                    </TableCell>
                                    {pickable && (
                                        <TableCell className="text-right align-top">
                                            {installed ? (
                                                <StatusText tone="success">Downloaded</StatusText>
                                            ) : moving ? (
                                                <StatusText tone="info" active>
                                                    Downloading
                                                </StatusText>
                                            ) : downloadable ? (
                                                <CatalogueDownloadAction
                                                    entry={entry}
                                                    variant={variant}
                                                    on={on}
                                                />
                                            ) : (
                                                <Tip
                                                    tip={
                                                        on.online
                                                            ? "Only an admin can download models."
                                                            : on.offline
                                                    }
                                                >
                                                    <Button variant="secondary" disabled>
                                                        <IconDownload />
                                                        Download
                                                    </Button>
                                                </Tip>
                                            )}
                                        </TableCell>
                                    )}
                                </TableRow>
                            );
                        })}
                    </TableBody>
                </Table>
            </div>
        </Block>
    );
}

function Licence({ entry }: { entry: CatalogEntry }) {
    return (
        <Block title="Licence">
            <div className="flex flex-col gap-2">
                <span className="flex flex-wrap items-baseline gap-x-3">
                    <span className="font-semibold">{entry.license_name}</span>
                    <span className="text-sm text-muted-foreground">
                        {`Commercial use: ${licenceUseLabel(entry.license_use).toLowerCase()}`}
                    </span>
                </span>
                <p className="text-muted-foreground">{entry.license_summary}</p>
                {entry.license_url && external(entry.license_url, "Read the licence", "w-fit")}
            </div>
        </Block>
    );
}

function Access({ entry, catalog }: { entry: CatalogEntry; catalog: CatalogResponse }) {
    return (
        <section
            id={ACCESS_ID}
            aria-label="Needs access from the publisher"
            className="flex scroll-mt-4 flex-col gap-2 rounded-md border p-3"
        >
            <span className="font-medium">Needs access from the publisher</span>
            <StatusText tone="warning" className="whitespace-normal">
                {catalog.token_configured
                    ? "Accept the licence on the publisher's page if you have not yet."
                    : "Downloads need a Hugging Face token with access."}
            </StatusText>
            <AccessSteps entry={entry} catalog={catalog} />
        </section>
    );
}

function Header({ entry, on }: { entry: CatalogEntry; on: Actions }) {
    const can = useCan();
    const installed = entry.added.find((added) => added.availability.state === "available");
    return (
        <>
            <SheetHeader>
                <div className="flex items-center gap-3">
                    <PublisherLogo publisher={entry.provider} name={entry.name} size="lg" />
                    <div className="flex min-w-0 flex-col gap-1">
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <SheetTitle>{entry.name}</SheetTitle>
                            {entry.recommended && <Badge variant="outline">Recommended</Badge>}
                        </div>
                        <SheetDescription>
                            {`${entry.provider} · ${parameters(entry)} · ${entry.license_name}`}
                        </SheetDescription>
                        <AddedStatus added={entry.added} />
                    </div>
                </div>
            </SheetHeader>
            {(can.build || installed) && (
                <div className="flex flex-wrap items-start gap-2">
                    <EntryAction entry={entry} on={on} progress={false} />
                    {installed && (
                        <Button variant="outline" asChild>
                            <Link href={modelPageHref(installed.key)}>
                                <IconArrowRight />
                                Open model page
                            </Link>
                        </Button>
                    )}
                </div>
            )}
        </>
    );
}

function Loading() {
    return (
        <Busy label="Loading the model" className="flex flex-col gap-panel-gap">
            <div className="flex items-center gap-3">
                <Skeleton className="size-12" />
                <div className="flex flex-col gap-1">
                    <SkeletonBar className="w-56 text-xl" />
                    <SkeletonBar small className="w-72" />
                </div>
            </div>
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-32 w-full" />
        </Busy>
    );
}

function Body({
    id,
    pool,
    hrefOf,
    onOpen,
    onClose,
}: {
    id: string;
    pool: string | undefined;
    hrefOf: (id: string) => string;
    onOpen: (id: string) => void;
    onClose: () => void;
}) {
    const router = useRouter();
    const refresh = useModelsRefresh();
    const catalog = useCatalog(pool);
    const data = catalog.data;
    const on: Actions = useMemo(
        () => ({
            requirements: () =>
                document.getElementById(ACCESS_ID)?.scrollIntoView({ block: "start" }),
            open: (path) => router.history.push(path),
            refresh,
            online: data?.online !== false,
            offline: offlineReason(data),
            tokenConfigured: Boolean(data?.token_configured),
        }),
        [router, refresh, data],
    );
    if (catalog.isLoading) {
        return (
            <>
                <SheetTitle className="sr-only">Loading model</SheetTitle>
                <Loading />
            </>
        );
    }
    if (!data) {
        return (
            <>
                <SheetTitle className="sr-only">Model</SheetTitle>
                <SectionError
                    error={catalog.error}
                    retry={catalog.refetch}
                    title="Couldn't load the catalogue"
                />
            </>
        );
    }
    const entry = data.entries.find((item) => item.id === id);
    if (!entry) {
        return (
            <>
                <SheetTitle className="sr-only">Not in the catalogue</SheetTitle>
                <ErrorState
                    variant="inset"
                    tone="neutral"
                    heading="h3"
                    title="Not in the catalogue"
                    primary={{ label: "Back to Discover", onClick: onClose }}
                >
                    {"Nothing in the catalogue is called "}
                    <code className="font-mono text-foreground">{id}</code>
                    {". It may have been removed from the catalogue."}
                </ErrorState>
            </>
        );
    }
    const link = (item: CatalogEntry) => <EntryLink entry={item} hrefOf={hrefOf} onOpen={onOpen} />;
    return (
        <>
            <Header entry={entry} on={on} />
            {entry.gated && <Access entry={entry} catalog={data} />}
            <About entry={entry} catalog={data} link={link} />
            <Formats entry={entry} catalog={data} on={on} />
            <Licence entry={entry} />
        </>
    );
}

export function DiscoverSheet({
    id,
    pool,
    hrefOf,
    onOpen,
    onClose,
}: {
    id: string | undefined;
    pool: string | undefined;
    hrefOf: (id: string) => string;
    onOpen: (id: string) => void;
    onClose: () => void;
}) {
    const popup = useRef<HTMLDivElement>(null);
    const [shown, setShown] = useState(id);
    if (id !== undefined && id !== shown) {
        setShown(id);
    }
    const current = id ?? shown;
    useEffect(() => {
        if (current !== undefined) {
            popup.current?.scrollTo({ top: 0 });
        }
    }, [current]);
    return (
        <Sheet open={id !== undefined} onOpenChange={(open) => !open && onClose()}>
            <SheetContent
                ref={popup}
                initialFocus={popup}
                className="flex flex-col gap-panel-gap overflow-y-auto sm:max-w-3xl"
            >
                {current !== undefined && (
                    <Body
                        key={current}
                        id={current}
                        pool={pool}
                        hrefOf={hrefOf}
                        onOpen={onOpen}
                        onClose={onClose}
                    />
                )}
            </SheetContent>
        </Sheet>
    );
}
