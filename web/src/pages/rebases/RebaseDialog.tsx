import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    Checkbox,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    Link,
    PickDialog,
    type PickOption,
    useToast,
} from "obp-ui";
import { useState } from "react";
import type { ModelRow } from "~/api/client";
import { useAllModels } from "~/api/queries";
import {
    REBASES_PATH,
    type RebasePlanModel,
    rebaseHref,
    rebaseKeys,
    startRebase,
    useRebasePlan,
} from "~/api/rebaseQueries";
import { FormRow, FormRows } from "~/components/FormRows";
import { PublisherLogo } from "~/components/PublisherLogo";
import { ErrorLine } from "~/components/Section";
import { SkeletonRows } from "~/components/Skeletons";

const ABOUT = "Nothing goes live until you choose.";
const STEPS = [
    "Takes each model's live version, or its newest finished one.",
    "Trains it again on the new base, with the same data and settings.",
    "Scores it on the same test rows, so old and new compare fairly.",
];

function baseOptions(rows: ModelRow[]): PickOption[] {
    return rows
        .filter(
            (row) => row.kind === "base" && row.availability.state === "available" && !row.teardown,
        )
        .map((row) => ({
            value: row.key,
            label: row.name,
            meta: row.serve_only ? `Serve only · ${row.serve_only.format}` : row.variant_label,
            icon: <PublisherLogo publisher={row.publisher} name={row.name} size="sm" />,
        }));
}

function sourceText(item: RebasePlanModel): string {
    const version = `v${item.source}${item.source_live ? " (live)" : ""}`;
    return `Rebuilds ${version} from ${item.from_base_name} · ${item.method_label ?? ""}`;
}

function ModelChoice({
    item,
    row,
    checked,
    onToggle,
}: {
    item: RebasePlanModel;
    row: ModelRow | undefined;
    checked: boolean;
    onToggle: (on: boolean) => void;
}) {
    const skipped = item.skip !== null && item.skip !== undefined;
    return (
        <Label className="flex items-start gap-3 px-3 py-2 font-normal hover:bg-secondary has-[[data-disabled]]:hover:bg-transparent">
            <Checkbox
                checked={checked}
                disabled={skipped}
                onCheckedChange={(value) => onToggle(value === true)}
                className="mt-1"
            />
            <PublisherLogo name={item.model_name} custom avatar={row?.avatar} size="sm" />
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate font-medium">{item.model_name}</span>
                <span className="text-sm whitespace-normal text-muted-foreground">
                    {skipped ? `Skipped: ${item.skip}` : sourceText(item)}
                </span>
            </span>
        </Label>
    );
}

function pickedOf(
    models: RebasePlanModel[],
    chosen: Set<string> | null,
    preferred: string[] | undefined,
): Set<string> {
    if (chosen) {
        return chosen;
    }
    const open = models.filter((item) => !item.skip).map((item) => item.model);
    const wanted = preferred && preferred.length > 0 ? new Set(preferred) : null;
    return new Set(wanted ? open.filter((key) => wanted.has(key)) : open);
}

function ModelList({
    plan,
    rows,
    picked,
    onPicked,
}: {
    plan: RebasePlanModel[];
    rows: ModelRow[];
    picked: Set<string>;
    onPicked: (next: Set<string>) => void;
}) {
    const open = plan.filter((item) => !item.skip);
    const everything = open.length > 0 && open.every((item) => picked.has(item.model));
    if (plan.length === 0) {
        return <p className="text-muted-foreground">No custom models yet.</p>;
    }
    return (
        <div className="flex flex-col gap-label">
            <div className="flex items-center justify-between gap-3">
                <span className="font-medium">Models</span>
                <span className="flex items-center gap-3">
                    <span className="text-sm tabular-nums text-muted-foreground">
                        {`${picked.size} of ${open.length} picked`}
                    </span>
                    <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={open.length === 0}
                        onClick={() =>
                            onPicked(new Set(everything ? [] : open.map((item) => item.model)))
                        }
                    >
                        {everything ? "Pick none" : "Pick all"}
                    </Button>
                </span>
            </div>
            <div className="flex max-h-80 flex-col divide-y overflow-y-auto rounded-md border">
                {plan.map((item) => (
                    <ModelChoice
                        key={item.model}
                        item={item}
                        row={rows.find((row) => row.kind === "custom" && row.key === item.model)}
                        checked={picked.has(item.model)}
                        onToggle={(on) => {
                            const next = new Set(picked);
                            if (on) {
                                next.add(item.model);
                            } else {
                                next.delete(item.model);
                            }
                            onPicked(next);
                        }}
                    />
                ))}
            </div>
        </div>
    );
}

export function RebaseDialog({
    open,
    onOpenChange,
    base,
    models,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    base?: string;
    models?: string[];
}) {
    const router = useRouter();
    const client = useQueryClient();
    const toast = useToast();
    const all = useAllModels();
    const rows = all.data ?? [];
    const options = baseOptions(rows);
    const [pickedBase, setPickedBase] = useState<string | null>(null);
    const [chosen, setChosen] = useState<Set<string> | null>(null);
    const target = base ?? pickedBase ?? "";
    const plan = useRebasePlan(target, [], open);
    const items = plan.data?.models ?? [];
    const picked = pickedOf(items, chosen, models);
    const starting = useMutation({
        mutationFn: () => startRebase(target, [...picked]),
        onSuccess: async (rebase) => {
            close();
            toast({
                title: `Rebase #${rebase.id} started`,
                description: `${rebase.counts.models - rebase.counts.skipped} models are rebuilding on ${rebase.base_name}.`,
                tone: "success",
            });
            await client.invalidateQueries({ queryKey: rebaseKeys.all });
            router.history.push(rebaseHref(rebase.id));
        },
    });
    const close = () => {
        setPickedBase(null);
        setChosen(null);
        starting.reset();
        onOpenChange(false);
    };
    const baseName = plan.data?.base_name ?? rows.find((row) => row.key === base)?.name ?? base;
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form
                    noValidate
                    className="contents"
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (target && picked.size > 0 && !starting.isPending) {
                            starting.mutate();
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>
                            {base ? `Rebase models onto ${baseName}` : "Rebase models"}
                        </DialogTitle>
                        <DialogDescription>
                            {ABOUT}{" "}
                            <Link href={REBASES_PATH} className="text-primary hover:underline">
                                Past rebases
                            </Link>
                        </DialogDescription>
                        <Collapsible className="flex flex-col gap-2">
                            <CollapsibleTrigger className="self-start font-normal text-muted-foreground hover:text-foreground">
                                How it works
                            </CollapsibleTrigger>
                            <CollapsibleContent>
                                <ol className="list-decimal pl-5 text-base text-muted-foreground">
                                    {STEPS.map((step) => (
                                        <li key={step}>{step}</li>
                                    ))}
                                </ol>
                            </CollapsibleContent>
                        </Collapsible>
                    </DialogHeader>
                    {!base && (
                        <FormRows labels="compact">
                            <FormRow id="rebase-base" label="New base">
                                <PickDialog
                                    id="rebase-base"
                                    title="Choose the new base"
                                    value={pickedBase}
                                    options={options}
                                    placeholder="Pick a base model"
                                    empty="No base on this install matches."
                                    onChange={(value) => {
                                        setPickedBase(value);
                                        setChosen(null);
                                    }}
                                />
                            </FormRow>
                        </FormRows>
                    )}
                    {target === "" ? null : plan.isLoading ? (
                        <SkeletonRows
                            label="Checking each model"
                            rows={3}
                            columns={["icon", "fill", "w-24"]}
                            className="rounded-md border"
                            rowClassName="h-10 px-3"
                        />
                    ) : (
                        plan.data && (
                            <ModelList
                                plan={items}
                                rows={rows}
                                picked={picked}
                                onPicked={setChosen}
                            />
                        )
                    )}
                    <ErrorLine error={plan.error ?? starting.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={!target || picked.size === 0}
                            loading={starting.isPending}
                        >
                            {picked.size === 1 ? "Rebase 1 model" : `Rebase ${picked.size} models`}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
