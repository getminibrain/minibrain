import { IconFile, IconTable, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    useToast,
} from "obp-ui";
import { useState } from "react";
import { api, unwrap } from "~/api/client";
import type { components } from "~/api/schema";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";
import { plural } from "./catalogue";
import { useDataRefresh } from "./parts";

type DemoDataItem = components["schemas"]["DemoDataItem"];
export type DemoDataRemoval = components["schemas"]["DemoDataRemoval"];

export const demoRemovalKey = ["demo-data", "removal"] as const;

export function useDemoRemoval(enabled = true) {
    return useQuery({
        queryKey: demoRemovalKey,
        queryFn: () => unwrap(api.GET("/api/demo-data/removal")),
        enabled,
    });
}

function countsOf(items: DemoDataItem[]): string {
    const datasets = items.filter((item) => item.kind === "dataset").length;
    const sources = items.length - datasets;
    return [datasets && plural(datasets, "dataset"), sources && plural(sources, "source")]
        .filter(Boolean)
        .join(" and ");
}

function ItemList({ items }: { items: DemoDataItem[] }) {
    return (
        <ul className="flex max-h-56 flex-col divide-y overflow-y-auto rounded-lg border">
            {items.map((item) => (
                <li key={`${item.kind}-${item.key}`} className="flex items-center gap-3 px-3 py-2">
                    <span
                        aria-hidden="true"
                        className="flex size-8 shrink-0 items-center justify-center rounded-md border bg-background text-muted-foreground [&>svg]:size-4"
                    >
                        {item.kind === "dataset" ? <IconTable /> : <IconFile />}
                    </span>
                    <span className="flex min-w-0 flex-col">
                        <span className="truncate font-medium">{item.name}</span>
                        <span className="text-sm text-pretty text-muted-foreground">
                            {item.reason ?? (item.kind === "dataset" ? "Dataset" : "Source")}
                        </span>
                    </span>
                </li>
            ))}
        </ul>
    );
}

function ItemGroup({ title, items }: { title: string; items: DemoDataItem[] }) {
    return (
        <div className="flex flex-col gap-2">
            <span className="text-sm text-muted-foreground tabular-nums">{title}</span>
            <ItemList items={items} />
        </div>
    );
}

function verb(items: DemoDataItem[], one: string, many: string): string {
    return items.length === 1 ? one : many;
}

export function RemoveDemoDataDialog({
    open,
    onOpenChange,
    onRemoved,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onRemoved?: (done: DemoDataRemoval) => void;
}) {
    const plan = useDemoRemoval(open);
    const refresh = useDataRefresh();
    const toast = useToast();
    const remove = useMutation({
        mutationFn: () => unwrap(api.DELETE("/api/demo-data")),
        onSuccess: async (done) => {
            onOpenChange(false);
            toast({
                title: done.removed.length > 0 ? "Demo data removed" : "No demo data removed",
                description:
                    done.kept.length > 0
                        ? `${countsOf(done.kept)} ${verb(done.kept, "stays", "stay")} while something uses ${verb(done.kept, "it", "them")}.`
                        : undefined,
                tone: done.kept.length > 0 ? "warning" : "success",
            });
            await refresh();
            await plan.refetch();
            onRemoved?.(done);
        },
    });
    const removed = plan.data?.removed ?? [];
    const kept = plan.data?.kept ?? [];
    const empty = plan.isSuccess && removed.length === 0 && kept.length === 0;
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-lg">
                <DialogHeader>
                    <DialogTitle>Remove demo data?</DialogTitle>
                    <DialogDescription>
                        The bundled demo sources and datasets go with their versions. Any a model
                        uses stay until that model is deleted. Data › Add › Demo data adds them
                        again. This cannot be undone.
                    </DialogDescription>
                </DialogHeader>
                {plan.isLoading && (
                    <SkeletonRows
                        label="Loading the demo data"
                        rows={3}
                        columns={["icon", "fill"]}
                        className="rounded-lg border"
                    />
                )}
                {empty && (
                    <p className="text-muted-foreground">There is no demo data on this install.</p>
                )}
                {removed.length > 0 && (
                    <ItemGroup
                        title={`${countsOf(removed)} ${verb(removed, "goes", "go")}`}
                        items={removed}
                    />
                )}
                {kept.length > 0 && (
                    <ItemGroup
                        title={`${countsOf(kept)} ${verb(kept, "stays", "stay")}`}
                        items={kept}
                    />
                )}
                <ErrorLine error={plan.error ?? remove.error} />
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant="destructive"
                        disabled={removed.length === 0}
                        loading={remove.isPending}
                        onClick={() => remove.mutate()}
                    >
                        <IconTrash />
                        Remove demo data
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function demoDataLine(found: DemoDataRemoval | undefined): string {
    if (!found) {
        return "";
    }
    if (found.removed.length === 0 && found.kept.length === 0) {
        return "There is no demo data on this install.";
    }
    const going = found.removed.length > 0 ? `${countsOf(found.removed)} can go.` : "";
    const staying =
        found.kept.length > 0
            ? `${countsOf(found.kept)} ${verb(found.kept, "stays", "stay")} while something uses ${verb(found.kept, "it", "them")}.`
            : "";
    return [going, staying].filter(Boolean).join(" ");
}

export function RemoveDemoDataButton({
    disabled,
    onRemoved,
}: {
    disabled?: boolean;
    onRemoved?: (done: DemoDataRemoval) => void;
}) {
    const [open, setOpen] = useState(false);
    return (
        <>
            <Button variant="outline" disabled={disabled} onClick={() => setOpen(true)}>
                <IconTrash />
                Remove demo data
            </Button>
            <RemoveDemoDataDialog open={open} onOpenChange={setOpen} onRemoved={onRemoved} />
        </>
    );
}
