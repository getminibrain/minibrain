import { IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
    Badge,
    Busy,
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
} from "obp-ui";
import { useState } from "react";
import { type BaseRemoval, api, unwrap } from "~/api/client";
import { ErrorLine } from "~/components/Section";
import { SkeletonBar } from "~/components/Skeletons";
import { count, plural } from "~/lib/format";
import { kindNoun } from "~/lib/jobs";
import { jobHref, modelPageHref } from "~/lib/modelLinks";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";
import { bytes } from "~/lib/time";

export type RemovalTarget = { key: string; name: string };

const LINK = "text-primary hover:underline";

function indexCount(found: number): string {
    return `${count(found)} ${found === 1 ? "index" : "indexes"}`;
}

function useRemoval(target: RemovalTarget | null) {
    return useQuery({
        queryKey: ["models", "removal", target?.key ?? ""],
        enabled: target !== null,
        staleTime: 0,
        queryFn: () =>
            unwrap(
                api.GET("/api/models/{name}/removal", {
                    params: { path: { name: target?.key ?? "" } },
                }),
            ),
    });
}

function Needs({ removal }: { removal: BaseRemoval }) {
    return (
        <ul className="flex flex-col divide-y rounded-md border">
            {removal.deployed && (
                <li className="flex items-center justify-between gap-3 px-3 py-2">
                    <Link href={modelPageHref(removal.key)} className={LINK}>
                        {removal.name}
                    </Link>
                    <Badge variant="info">Deployed</Badge>
                </li>
            )}
            {removal.models.map((model) => (
                <li key={model.key} className="flex items-center justify-between gap-3 px-3 py-2">
                    <Link href={modelPageHref(model.key)} className={LINK}>
                        {model.name}
                    </Link>
                    <Badge variant={model.live ? "info" : "outline"}>
                        {model.live ? "Deployed · built on it" : "Built on it"}
                    </Badge>
                </li>
            ))}
            {removal.jobs.map((job) => (
                <li key={job.id} className="flex items-center justify-between gap-3 px-3 py-2">
                    <Link href={jobHref(job)} className={LINK}>
                        {`${kindNoun(job.kind)} ${job.model_name ?? job.base_model_name ?? ""}`.trim()}
                    </Link>
                    <span className="font-mono text-sm text-muted-foreground">{`#${job.id}`}</span>
                </li>
            ))}
        </ul>
    );
}

function Indexes({ removal }: { removal: BaseRemoval }) {
    return (
        <div className="flex flex-col gap-2">
            <p className="text-foreground">
                {`Search stops in ${indexCount(removal.indexes.length)} until you download ${removal.name} again or pick another embedding model for ${removal.indexes.length === 1 ? "it" : "them"}. Documents and chunks stay.`}
            </p>
            <ul className="flex flex-col divide-y rounded-md border">
                {removal.indexes.map((index) => (
                    <li
                        key={index.model}
                        className="flex items-center justify-between gap-3 px-3 py-2"
                    >
                        <Link href={modelPageHref(index.model, "index")} className={LINK}>
                            {index.name}
                        </Link>
                        <span className="text-sm text-muted-foreground tabular-nums">
                            {`${plural(index.documents, "document")} · ${count(index.chunks)} chunks`}
                        </span>
                    </li>
                ))}
            </ul>
        </div>
    );
}

function Loading() {
    return (
        <Busy label="Checking what uses it" className="flex flex-col gap-2">
            <SkeletonBar className="w-3/4" />
            <SkeletonBar className="w-1/2" />
        </Busy>
    );
}

export function RemoveDownloadDialog({
    target,
    onOpenChange,
    onRemoved,
}: {
    target: RemovalTarget | null;
    onOpenChange: (open: boolean) => void;
    onRemoved: () => Promise<unknown>;
}) {
    const removal = useRemoval(target);
    const [acknowledged, setAcknowledged] = useState<string | null>(null);
    const remove = useMutation({
        mutationFn: () =>
            unwrap(
                api.DELETE("/api/models/{name}", {
                    params: { path: { name: target?.key ?? "" } },
                }),
            ),
        onSuccess: async () => {
            await onRemoved();
            onOpenChange(false);
        },
    });
    useResetWhenOpened(target, remove);
    const found = removal.data;
    const blocked = Boolean(found?.refusal);
    const stops = (found?.indexes.length ?? 0) > 0;
    const ready = found !== undefined && !blocked && (!stops || acknowledged === target?.key);
    const name = target?.name ?? "";
    return (
        <Dialog
            open={target !== null}
            onOpenChange={(open) => {
                onOpenChange(open);
                if (!open) {
                    setAcknowledged(null);
                    remove.reset();
                }
            }}
        >
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>
                        {blocked ? `${name} is in use` : `Remove ${name} download?`}
                    </DialogTitle>
                    <DialogDescription>
                        {blocked
                            ? "Remove what needs it first, then try again."
                            : `Deletes its files${found?.size_bytes ? ` (${bytes(found.size_bytes)})` : ""} from this install. Download it again from Discover at any time.`}
                    </DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-3">
                    {removal.isPending && <Loading />}
                    <ErrorLine error={removal.error ?? remove.error} />
                    {found && blocked && <Needs removal={found} />}
                    {found && !blocked && stops && <Indexes removal={found} />}
                    {found && !blocked && stops && (
                        <Label className="flex items-center gap-2 font-normal">
                            <Checkbox
                                checked={acknowledged === target?.key}
                                onCheckedChange={(value) =>
                                    setAcknowledged(value === true ? (target?.key ?? null) : null)
                                }
                            />
                            {`Stop search in ${indexCount(found.indexes.length)}`}
                        </Label>
                    )}
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        {blocked ? "Close" : "Cancel"}
                    </Button>
                    {!blocked && (
                        <Button
                            variant="destructive"
                            disabled={!ready}
                            loading={remove.isPending}
                            onClick={() => remove.mutate()}
                        >
                            <IconTrash />
                            Remove download
                        </Button>
                    )}
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
