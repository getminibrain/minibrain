import {
    IconCircleX,
    IconDownload,
    IconExternalLink,
    IconKey,
    IconRotate,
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
    Tooltip,
    TooltipContent,
    TooltipTrigger,
} from "obp-ui";
import { useState } from "react";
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
import { ReadLink } from "./AddModelSummary";
import { bestFit } from "./DiscoverFilters";
import { cancelJob } from "./dialogs";

export function CatalogueDownloadAction({
    entry,
    variant,
    on,
}: { entry: CatalogEntry; variant: CatalogVariantInfo; on: Actions }) {
    const [open, setOpen] = useState(false);
    const [accepted, setAccepted] = useState(false);
    const download = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/catalog/{catalog_id}/download", {
                    params: { path: { catalog_id: entry.id } },
                    body: { variant: variant.id, accept_license: true },
                }),
            ),
        onSuccess: async () => {
            setOpen(false);
            setAccepted(false);
            await on.refresh();
        },
    });

    return (
        <>
            <div className="flex justify-end">
                <Button onClick={() => setOpen(true)}>
                    <IconDownload />
                    Download
                </Button>
            </div>
            <Dialog
                open={open}
                onOpenChange={(next) => {
                    setOpen(next);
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
                            {`This downloads ${variant.label} for this install. Accepting the ${entry.license_name} records acceptance for this install.`}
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
                            <span>{`I accept the ${entry.license_name} for this install.`}</span>
                        </Label>
                        <ErrorLine error={download.error} />
                    </div>
                    <DialogFooter>
                        <Button variant="outline" onClick={() => setOpen(false)}>
                            Cancel
                        </Button>
                        <Button
                            disabled={!accepted}
                            loading={download.isPending}
                            onClick={() => download.mutate()}
                        >
                            <IconDownload />
                            Download
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </>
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

export function EntryAction({
    entry,
    on,
    progress: showProgress = true,
}: {
    entry: CatalogEntry;
    on: Actions;
    progress?: boolean;
}) {
    const available = entry.added.find((added) => added.availability.state === "available");
    const moving = entry.added.find((added) =>
        ["downloading", "importing"].includes(added.availability.state),
    );
    const failed = entry.added.find((added) => added.availability.state === "not_downloaded");
    const retry = useMutation({
        mutationFn: (key: string) =>
            unwrap(api.POST("/api/models/{name}/retry", { params: { path: { name: key } } })),
        onSuccess: on.refresh,
    });
    const can = useCan();
    if (!can.build) {
        return null;
    }
    if (moving) {
        const progress = moving.availability.progress;
        return (
            <div className="flex items-center justify-end gap-2">
                {showProgress && (
                    <StatusText
                        tone="info"
                        active
                        progress={percentOf(progress)}
                        className="text-sm tabular-nums"
                    >
                        {moving.availability.state === "importing" ? "Importing" : "Downloading"}
                        {progress !== null && progress !== undefined
                            ? ` · ${Math.round(progress * 100)}%`
                            : "…"}
                    </StatusText>
                )}
                {moving.availability.job_id !== null &&
                    moving.availability.job_id !== undefined && (
                        <Button
                            variant="ghost"
                            onClick={() =>
                                cancelJob(moving.availability.job_id ?? 0).then(on.refresh)
                            }
                        >
                            <IconCircleX />
                            Cancel
                        </Button>
                    )}
            </div>
        );
    }
    if (available) {
        return (
            <div className="flex justify-end">
                <StatusText tone="success">Downloaded</StatusText>
            </div>
        );
    }
    if (!can.admin) {
        return null;
    }
    const variant = bestFit(entry);
    if (!on.online) {
        return (
            <div className="flex justify-end gap-1">
                <Tooltip>
                    <TooltipTrigger asChild>
                        <span>
                            <Button disabled>
                                <IconDownload />
                                Download
                            </Button>
                        </span>
                    </TooltipTrigger>
                    <TooltipContent className="max-w-xs whitespace-normal">
                        {on.offline}
                    </TooltipContent>
                </Tooltip>
            </div>
        );
    }
    if (failed) {
        return (
            <div className="flex flex-col items-end gap-1">
                <Button
                    variant="outline"
                    onClick={() => retry.mutate(failed.key)}
                    loading={retry.isPending}
                >
                    <IconRotate />
                    Retry
                </Button>
                {failed.error && (
                    <span className="max-w-56 truncate text-sm text-destructive">
                        {failed.error}
                    </span>
                )}
            </div>
        );
    }
    if (entry.gated && !on.tokenConfigured) {
        return (
            <div className="flex justify-end">
                <Button onClick={() => on.requirements(entry)}>
                    <IconKey />
                    Get access
                </Button>
            </div>
        );
    }
    return <CatalogueDownloadAction entry={entry} variant={variant} on={on} />;
}
