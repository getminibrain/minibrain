import { IconFlask } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    CheckboxField,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    useToast,
} from "obp-ui";
import { type ComponentProps, type ReactNode, useState } from "react";
import { type CatalogEntry, type DemoDataInfo, api, unwrap } from "~/api/client";
import { useCatalog, useDemoData } from "~/api/queries";
import type { components } from "~/api/schema";
import { ErrorLine, errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { count, plural } from "~/lib/format";
import { bytes } from "~/lib/time";
import { ReadLink, licenceName } from "../models/AddModelSummary";
import { useModelsRefresh } from "../models/dialogs";
import { DATASETS_GROUP, itemHref } from "./catalogue";
import { modelHref, useDataRefresh } from "./parts";

type DemoDataAdded = components["schemas"]["DemoDataAdded"];

export type DemoPick = { datasets: boolean; large: boolean; model: boolean };

const STARTING_PICK: DemoPick = { datasets: true, large: false, model: false };

export type DemoBase = { entry: CatalogEntry; here: boolean };

export function useDemoBase(): DemoBase | null {
    const catalog = useCatalog();
    const entry = catalog.data?.entries.find((item) => item.id === catalog.data?.demo_base);
    if (!entry) {
        return null;
    }
    const here = entry.added.some(
        (added) => added.key === entry.id && added.availability.state !== "not_downloaded",
    );
    return { entry, here };
}

function setsLine(demos: DemoDataInfo[]): string {
    const sets = demos.filter((demo) => !demo.large && !demo.documents).length;
    const documents = demos
        .filter((demo) => demo.documents)
        .reduce((sum, demo) => sum + demo.rows, 0);
    const parts = [`${plural(sets, "dataset")} in a Demo folder`];
    if (documents > 0) {
        parts.push(`${count(documents)} HR policies for an index`);
    }
    return `${parts.join(", ")}.`;
}

function largeLine(demos: DemoDataInfo[]): string {
    const large = demos.filter((demo) => demo.large);
    return `${large.map((demo) => `${demo.name} (${count(demo.rows)} rows)`).join(", ")}, as sources.`;
}

function modelLine(base: DemoBase | null, admin: boolean): string {
    if (!base) {
        return "A classifier on Demo travel intents.";
    }
    const name = base.entry.name;
    if (base.here) {
        return `A classifier on Demo travel intents, on ${name}.`;
    }
    const size = base.entry.variants[0]?.size_bytes;
    const download = size ? ` (${bytes(size)})` : "";
    return admin
        ? `A classifier on Demo travel intents. Downloads ${name}${download} first, under the ${licenceName(base.entry.license_name)}; adding it accepts it.`
        : `A classifier on Demo travel intents, on ${name}, which an admin downloads first.`;
}

function addedText(added: DemoDataAdded): string {
    const parts = [
        added.datasets.length > 0 ? `${plural(added.datasets.length, "dataset")} in Demo` : "",
        added.sources.length > 0 && added.datasets.length === 0
            ? plural(added.sources.length, "source")
            : "",
        added.model ? `model ${added.model.name}` : "",
    ].filter(Boolean);
    const download = added.model?.download_bytes
        ? ` ${added.model.base_name} (${bytes(added.model.download_bytes)}) is downloading; v0 is scored once it is here.`
        : "";
    return `${parts.join(" and ")}.${download}`;
}

function confirmLabel(chosen: DemoPick): string {
    const data = chosen.datasets || chosen.large;
    if (data && chosen.model) {
        return "Add demo data and model";
    }
    return chosen.model ? "Add the demo model" : "Add demo data";
}

export function useAddDemo({
    onAdded,
    go = false,
}: { onAdded?: (added: DemoDataAdded) => void; go?: boolean } = {}) {
    const router = useRouter();
    const toast = useToast();
    const refreshData = useDataRefresh();
    const refreshModels = useModelsRefresh();
    return useMutation({
        mutationFn: (body: DemoPick & { accept_license: boolean }) =>
            unwrap(api.POST("/api/demo-data", { body })),
        onSuccess: async (added) => {
            const target = added.model ? modelHref(added.model.slug) : itemHref(DATASETS_GROUP);
            if (go) {
                router.history.push(target);
            }
            await Promise.all([refreshData(), refreshModels()]);
            onAdded?.(added);
            toast({
                title: "Demo data added",
                description: addedText(added),
                tone: "success",
                action: go
                    ? undefined
                    : { label: "Open", onClick: () => router.history.push(target) },
            });
        },
    });
}

function DemoDataDialog({
    open,
    onOpenChange,
    start,
    go = false,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    start: DemoPick;
    go?: boolean;
}) {
    const can = useCan();
    const demos = useDemoData();
    const base = useDemoBase();
    const baseLoading = useCatalog().isPending;
    const [pick, setPick] = useState<DemoPick>(start);
    const list = demos.data ?? [];
    const hasLarge = list.some((demo) => demo.large);
    const modelBlocked = base !== null && !base.here && !can.admin;
    const chosen = { ...pick, large: pick.large && hasLarge, model: pick.model && !modelBlocked };
    const add = useAddDemo({ onAdded: () => onOpenChange(false), go });
    const set = (key: keyof DemoPick) => (checked: boolean | "indeterminate") =>
        setPick((current) => ({ ...current, [key]: checked === true }));
    const nothing = !chosen.datasets && !chosen.large && !chosen.model;
    const waiting = chosen.model && base === null && baseLoading;
    return (
        <Dialog
            open={open}
            onOpenChange={(next) => {
                if (!add.isPending) {
                    onOpenChange(next);
                }
            }}
        >
            <DialogContent className="sm:max-w-xl">
                <DialogHeader>
                    <DialogTitle>Add demo data and a model</DialogTitle>
                    <DialogDescription>
                        Small invented or public sets to try every step on. They delete like your
                        own data.
                    </DialogDescription>
                </DialogHeader>
                <div className="flex flex-col divide-y rounded-lg border">
                    <CheckboxField
                        id="demo-datasets"
                        className="w-full px-4 py-3"
                        checked={pick.datasets}
                        onCheckedChange={set("datasets")}
                        disabled={add.isPending}
                        label="Demo sources and datasets"
                        description={demos.data ? setsLine(list) : "Listing the demo sets…"}
                    />
                    {hasLarge && (
                        <CheckboxField
                            id="demo-large"
                            className="w-full px-4 py-3"
                            checked={pick.large}
                            onCheckedChange={set("large")}
                            disabled={add.isPending}
                            label="Large demo datasets"
                            description={largeLine(list)}
                        />
                    )}
                    <CheckboxField
                        id="demo-model"
                        className="w-full px-4 py-3"
                        checked={chosen.model}
                        onCheckedChange={set("model")}
                        disabled={add.isPending || modelBlocked}
                        label="A demo model"
                        description={
                            <>
                                {modelLine(base, can.admin)}
                                {base && !base.here && can.admin && (
                                    <>
                                        {" "}
                                        <ReadLink href={base.entry.license_url} />
                                    </>
                                )}
                            </>
                        }
                    />
                </div>
                <ErrorLine error={demos.error} />
                {add.error ? <p className="text-destructive">{errorMessage(add.error)}</p> : null}
                <DialogFooter>
                    <Button
                        variant="outline"
                        disabled={add.isPending}
                        onClick={() => onOpenChange(false)}
                    >
                        Cancel
                    </Button>
                    <Button
                        loading={add.isPending}
                        disabled={nothing || waiting}
                        onClick={() =>
                            add.mutate({
                                ...chosen,
                                accept_license: chosen.model && base !== null && !base.here,
                            })
                        }
                    >
                        <IconFlask />
                        {add.isPending ? "Adding…" : confirmLabel(chosen)}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function useDemoDataDialog(
    start: Partial<DemoPick> = {},
    go = false,
): {
    open: () => void;
    dialog: ReactNode;
} {
    const [shown, setShown] = useState(false);
    const [round, setRound] = useState(0);
    return {
        open: () => {
            setRound((value) => value + 1);
            setShown(true);
        },
        dialog: (
            <DemoDataDialog
                key={round}
                open={shown}
                onOpenChange={setShown}
                start={{ ...STARTING_PICK, ...start }}
                go={go}
            />
        ),
    };
}

export function AddDemoDataButton({
    label = "Add demo data",
    start,
    variant = "outline",
    className,
    go = false,
}: {
    label?: string;
    start?: Partial<DemoPick>;
    variant?: ComponentProps<typeof Button>["variant"];
    className?: string;
    go?: boolean;
}) {
    const demo = useDemoDataDialog(start, go);
    return (
        <>
            <Button variant={variant} className={className} onClick={demo.open}>
                <IconFlask />
                {label}
            </Button>
            {demo.dialog}
        </>
    );
}
