import {
    IconArrowRight,
    IconDownload,
    IconExternalLink,
    IconKey,
    IconRotate,
    IconTrash,
    IconX,
} from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Checkbox,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    Link,
    RowAction,
    Tip,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type CatalogEntry,
    type CatalogResponse,
    type CatalogVariantInfo,
    api,
    unwrap,
} from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { StatusText, percentOf } from "~/components/models/StatusText";
import { useCan } from "~/lib/access";
import { modelPageHref } from "~/lib/modelLinks";
import { bytes } from "~/lib/time";
import { ReadLink, licenceName } from "./AddModelSummary";
import { bestFit } from "./DiscoverFilters";
import { type RemovalTarget, RemoveDownloadDialog } from "./RemoveDownload";
import { cancelJob } from "./dialogs";

type Added = CatalogEntry["added"][number];

export type DownloadState =
    | { kind: "removing"; added: Added }
    | { kind: "moving"; added: Added; importing: boolean; progress: number | null }
    | { kind: "downloaded"; added: Added }
    | { kind: "failed"; added: Added }
    | { kind: "none" };

const MOVING = ["downloading", "importing"];

export function downloadState(added: Added[]): DownloadState {
    const removing = added.find((item) => item.removing);
    if (removing) {
        return { kind: "removing", added: removing };
    }
    const moving = added.find((item) => MOVING.includes(item.availability.state));
    if (moving) {
        return {
            kind: "moving",
            added: moving,
            importing: moving.availability.state === "importing",
            progress: moving.availability.progress ?? null,
        };
    }
    const downloaded = added.find((item) => item.availability.state === "available");
    if (downloaded) {
        return { kind: "downloaded", added: downloaded };
    }
    const failed = added.find((item) => item.availability.state === "not_downloaded");
    return failed ? { kind: "failed", added: failed } : { kind: "none" };
}

function movingText(importing: boolean, progress: number | null): string {
    const verb = importing ? "Importing" : "Downloading";
    return progress === null ? `${verb}…` : `${verb} · ${Math.round(progress * 100)}%`;
}

export function DownloadStatus({
    added,
    linked = false,
    className = "text-sm",
}: {
    added: Added[];
    linked?: boolean;
    className?: string;
}) {
    const state = downloadState(added);
    if (state.kind === "removing") {
        return (
            <StatusText tone="neutral" active className={className}>
                Removing download…
            </StatusText>
        );
    }
    if (state.kind === "moving") {
        return (
            <StatusText
                tone="info"
                active
                progress={percentOf(state.progress)}
                className={`${className} tabular-nums`}
            >
                {movingText(state.importing, state.progress)}
            </StatusText>
        );
    }
    if (state.kind === "downloaded") {
        const status = (
            <StatusText tone="success" className={className}>
                Downloaded
            </StatusText>
        );
        return linked ? (
            <Link href={modelPageHref(state.added.key)} className="w-fit hover:underline">
                {status}
            </Link>
        ) : (
            status
        );
    }
    if (state.kind === "failed") {
        return (
            <StatusText tone="destructive" className={className}>
                Download failed
            </StatusText>
        );
    }
    return null;
}

export type Actions = {
    requirements: (entry: CatalogEntry) => void;
    open: (path: string) => void;
    refresh: () => Promise<unknown>;
    online: boolean;
    offline: string;
    tokenConfigured: boolean;
};

export function offlineReason(data: CatalogResponse | undefined): string {
    const why = data?.offline_forced
        ? "Offline mode"
        : `No connection to ${data?.endpoint ?? "the hub"}`;
    return `${why}: downloads need a connection. Import model works offline.`;
}

function DownloadDialog({
    entry,
    variant,
    on,
    onOpenChange,
}: {
    entry: CatalogEntry;
    variant: CatalogVariantInfo | null;
    on: Actions;
    onOpenChange: (open: boolean) => void;
}) {
    const [accepted, setAccepted] = useState(false);
    const download = useMutation({
        mutationFn: (chosen: CatalogVariantInfo) =>
            unwrap(
                api.POST("/api/catalog/{catalog_id}/download", {
                    params: { path: { catalog_id: entry.id } },
                    body: { variant: chosen.id, accept_license: true },
                }),
            ),
        onSuccess: async () => {
            onOpenChange(false);
            setAccepted(false);
            await on.refresh();
        },
    });
    return (
        <Dialog
            open={variant !== null}
            onOpenChange={(next) => {
                onOpenChange(next);
                if (!next) {
                    setAccepted(false);
                    download.reset();
                }
            }}
        >
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>{`Download ${entry.name}?`}</DialogTitle>
                    <DialogDescription>
                        {variant
                            ? `${variant.label} · ${bytes(variant.size_bytes)}. Accepting the ${licenceName(entry.license_name)} records acceptance for this install.`
                            : ""}
                    </DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-3">
                    <p className="text-sm text-muted-foreground">{entry.license_summary}</p>
                    {entry.license_url && <ReadLink href={entry.license_url} />}
                    <Label className="flex items-start gap-2 leading-snug font-normal">
                        <Checkbox
                            checked={accepted}
                            onCheckedChange={(value) => setAccepted(value === true)}
                            className="mt-px"
                        />
                        <span>{`I accept the ${licenceName(entry.license_name)} for this install.`}</span>
                    </Label>
                    <ErrorLine error={download.error} />
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        disabled={!accepted || variant === null}
                        loading={download.isPending}
                        onClick={() => variant && download.mutate(variant)}
                    >
                        <IconDownload />
                        Download
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function useDownloads(entry: CatalogEntry, on: Actions) {
    const [variant, setVariant] = useState<CatalogVariantInfo | null>(null);
    const [removing, setRemoving] = useState<RemovalTarget | null>(null);
    const retry = useMutation({
        mutationFn: (key: string) =>
            unwrap(api.POST("/api/models/{name}/retry", { params: { path: { name: key } } })),
        onSuccess: on.refresh,
    });
    const dialogs: ReactNode = (
        <>
            <DownloadDialog
                entry={entry}
                variant={variant}
                on={on}
                onOpenChange={(open) => !open && setVariant(null)}
            />
            <RemoveDownloadDialog
                target={removing}
                onOpenChange={(open) => !open && setRemoving(null)}
                onRemoved={on.refresh}
            />
        </>
    );
    return {
        download: setVariant,
        remove: (added: Added) => setRemoving({ key: added.key, name: entry.name }),
        cancel: (added: Added) => cancelJob(added.availability.job_id ?? 0).then(on.refresh),
        retry,
        dialogs,
    };
}

type Downloads = ReturnType<typeof useDownloads>;

function downloadBlock(on: Actions, admin: boolean): string | null {
    if (!admin) {
        return "Only an admin can download models.";
    }
    return on.online ? null : on.offline;
}

export function EntryRowActions({ entry, on }: { entry: CatalogEntry; on: Actions }) {
    const can = useCan();
    const flow = useDownloads(entry, on);
    if (!can.build) {
        return null;
    }
    const state = downloadState(entry.added);
    const buttons: ReactNode[] = [];
    if (state.kind === "moving" && state.added.availability.job_id) {
        buttons.push(
            <RowAction
                key="cancel"
                label={state.importing ? "Cancel import" : "Cancel download"}
                icon={<IconX />}
                onClick={() => flow.cancel(state.added)}
            />,
        );
    } else if (state.kind === "downloaded") {
        buttons.push(
            <RowAction
                key="open"
                label="Open model page"
                icon={<IconArrowRight />}
                onClick={() => on.open(modelPageHref(state.added.key))}
            />,
        );
        if (can.admin) {
            buttons.push(
                <RowAction
                    key="remove"
                    label="Remove download"
                    icon={<IconTrash />}
                    destructive
                    onClick={() => flow.remove(state.added)}
                />,
            );
        }
    } else if (state.kind === "failed" && can.admin) {
        buttons.push(
            <RowAction
                key="retry"
                label="Retry download"
                icon={<IconRotate />}
                blocked={on.online ? null : on.offline}
                onClick={() => flow.retry.mutate(state.added.key)}
            />,
        );
    } else if (state.kind === "none" && can.admin && entry.gated && !on.tokenConfigured) {
        buttons.push(
            <RowAction
                key="access"
                label="Get access"
                icon={<IconKey />}
                onClick={() => on.requirements(entry)}
            />,
        );
    } else if (state.kind === "none" && can.admin) {
        buttons.push(
            <RowAction
                key="download"
                label={`Download · ${bytes(bestFit(entry).size_bytes)}`}
                icon={<IconDownload />}
                blocked={downloadBlock(on, can.admin)}
                onClick={() => flow.download(bestFit(entry))}
            />,
        );
    }
    if (buttons.length === 0) {
        return null;
    }
    return (
        <>
            {buttons}
            {flow.dialogs}
        </>
    );
}

function MovingActions({ entry, flow }: { entry: CatalogEntry; flow: Downloads }) {
    const state = downloadState(entry.added);
    if (state.kind !== "moving") {
        return null;
    }
    return (
        <>
            <DownloadStatus added={entry.added} className="text-base" />
            {state.added.availability.job_id ? (
                <Button variant="outline" onClick={() => flow.cancel(state.added)}>
                    <IconX />
                    Cancel
                </Button>
            ) : null}
        </>
    );
}

export function EntryActions({
    entry,
    on,
    open = true,
}: {
    entry: CatalogEntry;
    on: Actions;
    open?: boolean;
}) {
    const can = useCan();
    const flow = useDownloads(entry, on);
    const state = downloadState(entry.added);
    const variant = bestFit(entry);
    let body: ReactNode = null;
    if (state.kind === "removing") {
        body = <DownloadStatus added={entry.added} className="text-base" />;
    } else if (state.kind === "moving") {
        body = <MovingActions entry={entry} flow={flow} />;
    } else if (state.kind === "downloaded") {
        body = (
            <>
                {open && (
                    <Button variant="outline" asChild>
                        <Link href={modelPageHref(state.added.key)}>
                            <IconArrowRight />
                            Open model page
                        </Link>
                    </Button>
                )}
                {can.admin && (
                    <Button variant="destructive-outline" onClick={() => flow.remove(state.added)}>
                        <IconTrash />
                        Remove download
                    </Button>
                )}
            </>
        );
    } else if (!can.admin) {
        body = null;
    } else if (state.kind === "failed") {
        body = (
            <>
                <Button
                    variant="outline"
                    disabled={!on.online}
                    loading={flow.retry.isPending}
                    onClick={() => flow.retry.mutate(state.added.key)}
                >
                    <IconRotate />
                    Retry download
                </Button>
                {state.added.error && (
                    <span className="max-w-72 truncate text-sm text-destructive">
                        {state.added.error}
                    </span>
                )}
            </>
        );
    } else if (entry.gated && !on.tokenConfigured) {
        body = (
            <Button onClick={() => on.requirements(entry)}>
                <IconKey />
                Get access
            </Button>
        );
    } else {
        const blocked = downloadBlock(on, can.admin);
        body = (
            <Tip tip={blocked ?? ""}>
                <span>
                    <Button disabled={blocked !== null} onClick={() => flow.download(variant)}>
                        <IconDownload />
                        {`Download · ${bytes(variant.size_bytes)}`}
                    </Button>
                </span>
            </Tip>
        );
    }
    if (body === null) {
        return null;
    }
    return (
        <div className="flex flex-wrap items-center gap-2">
            {body}
            {flow.dialogs}
        </div>
    );
}

export function VariantAction({
    entry,
    variant,
    on,
}: {
    entry: CatalogEntry;
    variant: CatalogVariantInfo;
    on: Actions;
}) {
    const can = useCan();
    const flow = useDownloads(entry, on);
    const added = entry.added.filter((item) => item.variant_id === variant.id);
    const state = downloadState(added);
    if (state.kind === "downloaded") {
        return (
            <span className="flex items-center justify-end gap-1">
                <DownloadStatus added={added} />
                {can.admin && (
                    <RowAction
                        label="Remove download"
                        icon={<IconTrash />}
                        destructive
                        onClick={() => flow.remove(state.added)}
                    />
                )}
                {flow.dialogs}
            </span>
        );
    }
    if (state.kind === "moving" || state.kind === "removing") {
        return <DownloadStatus added={added} />;
    }
    const blocked =
        downloadBlock(on, can.admin) ??
        (entry.gated && !on.tokenConfigured ? "Needs access from the publisher first." : null);
    return (
        <span className="flex justify-end">
            <Tip tip={blocked ?? ""}>
                <span>
                    <Button
                        variant="outline"
                        disabled={blocked !== null}
                        onClick={() => flow.download(variant)}
                    >
                        <IconDownload />
                        Download
                    </Button>
                </span>
            </Tip>
            {flow.dialogs}
        </span>
    );
}

export function AccessSteps({
    entry,
    catalog,
}: { entry?: CatalogEntry; catalog: CatalogResponse }) {
    const page = entry ? `${catalog.endpoint}/${entry.repo}` : catalog.endpoint;
    return (
        <ol className="list-decimal space-y-1 pl-5">
            <li>Create or sign in to an account on {catalog.endpoint.replace("https://", "")}.</li>
            <li>
                Open{" "}
                <a
                    href={page}
                    target="_blank"
                    rel="noreferrer"
                    className="text-primary hover:underline"
                >
                    the model page
                    <IconExternalLink className="ml-0.5 inline size-3.5" />
                </a>{" "}
                and accept the licence; access is usually granted within minutes.
            </li>
            <li>
                Set <span className="font-mono">HF_TOKEN</span> on the minibrain server and restart
                it.{" "}
                {catalog.token_configured ? (
                    <StatusText tone="success">Token configured</StatusText>
                ) : (
                    <StatusText tone="warning">No token configured</StatusText>
                )}
            </li>
        </ol>
    );
}
