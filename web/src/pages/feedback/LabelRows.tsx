import { IconArrowRight, IconTags, IconX } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    Link,
    NumberField,
    RadioGroup,
    RadioGroupItem,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    useToast,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, unwrap } from "~/api/client";
import { useModels } from "~/api/queries";
import { INSIDE_NETWORK, PROVIDER_LABELS, useReferenceModels } from "~/api/referenceQueries";
import {
    type LabellingEstimate,
    type LabellingPlan,
    type LabellingRunInfo,
    isLabelling,
    upstreamKeys,
    useLabelling,
    useLabellingRuns,
} from "~/api/upstreamQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { money } from "~/lib/cost";
import { count } from "~/lib/format";
import { jobPageHref } from "~/lib/jobs";
import { ProviderMark, SentBox } from "~/pages/models/detail/evaluation/references";

const SETTINGS_PATH = "/settings/reference-models";
const SHOWN_RUNS = 3;
const OUTPUTS: Record<LabellingPlan["output"], string> = {
    labels: "its labels",
    json: "its JSON schema",
    text: "free text",
};

type Draft = {
    model: string | null;
    reference: number | null;
    samples: number;
    rows: number | null;
};

function planText(plan: LabellingPlan): string {
    if (plan.ready === 0) {
        return `Every row of ${plan.dataset} has an answer or already waits for review.`;
    }
    const ready = `${count(plan.ready)} ${plan.ready === 1 ? "row" : "rows"} of ${plan.dataset} have no answer yet`;
    const waiting = plan.waiting > 0 ? `; ${count(plan.waiting)} more already wait for review` : "";
    return `${ready}${waiting}.`;
}

function sentWith(model: string, plan: LabellingPlan): string {
    const output = OUTPUTS[plan.output];
    if (plan.corrections === 0) {
        return `${model}'s instructions and ${output}`;
    }
    const answers = `${count(plan.corrections)} ${plan.corrections === 1 ? "answer" : "answers"}`;
    return `${model}'s instructions, ${output} and, as examples, the ${answers} people corrected`;
}

function tokens(value: number): string {
    return value >= 10_000
        ? `${(value / 1000).toLocaleString(undefined, { maximumFractionDigits: 0 })}k`
        : count(value);
}

function EstimateText({ estimate }: { estimate: LabellingEstimate }) {
    const requests = `${count(estimate.requests)} ${estimate.requests === 1 ? "request" : "requests"}`;
    const used = `about ${tokens(estimate.prompt_tokens)} input and ${tokens(estimate.completion_tokens)} output tokens`;
    return (
        <span className="tabular-nums">
            {`${requests}, ${used}: about `}
            <span className="font-semibold">{money(estimate.total, estimate.currency)}</span>
            {" at list price."}
        </span>
    );
}

function WhatIsSent({
    model,
    plan,
    estimate,
}: {
    model: string;
    plan: LabellingPlan;
    estimate: LabellingEstimate | undefined;
}) {
    const where = estimate
        ? `${PROVIDER_LABELS[estimate.provider]} at ${estimate.host}`
        : "the provider you pick";
    const inside = estimate?.inside_network === true;
    const title = inside
        ? `These rows go to ${where} and stay inside your network`
        : `These rows leave this install for ${where}`;
    const terms = inside ? "" : " The provider's own terms apply to them.";
    return (
        <SentBox inside={inside} title={title}>
            <span className="text-sm text-muted-foreground">
                {`Each row without an answer, with ${sentWith(model, plan)}.${terms} The answers wait on this page for review, and every run is recorded in the audit log.`}
            </span>
            {estimate && (
                <span className="text-sm">
                    <EstimateText estimate={estimate} />
                </span>
            )}
        </SentBox>
    );
}

function useEstimate(draft: Draft, ready: boolean) {
    return useQuery({
        queryKey: ["labelling-estimate", draft],
        queryFn: () =>
            unwrap(
                api.POST("/api/models/{name}/labelling/estimate", {
                    params: { path: { name: draft.model ?? "" } },
                    body: {
                        reference_model_id: draft.reference ?? 0,
                        samples: draft.samples,
                        rows: draft.rows,
                    },
                }),
            ),
        enabled: ready,
        retry: false,
    });
}

function LabelDialog({
    open,
    onOpenChange,
}: { open: boolean; onOpenChange: (open: boolean) => void }) {
    const toast = useToast();
    const client = useQueryClient();
    const can = useCan();
    const models = useModels();
    const references = useReferenceModels(open);
    const usable = (references.data?.models ?? []).filter((item) => item.key_set && !item.problem);
    const [draft, setDraft] = useState<Draft>({
        model: null,
        reference: null,
        samples: 3,
        rows: null,
    });
    const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));
    const labelling = useLabelling(open ? draft.model : null);
    const plan = labelling.data?.plan ?? null;
    const reference = draft.reference ?? usable[0]?.id ?? null;
    const chosen = { ...draft, reference };
    const ready = open && plan !== null && plan.ready > 0 && reference !== null;
    const estimate = useEstimate(chosen, ready);
    const modelName = (models.data ?? []).find((item) => item.key === draft.model)?.name ?? "";
    const start = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/labelling", {
                    params: { path: { name: chosen.model ?? "" } },
                    body: {
                        reference_model_id: reference ?? 0,
                        samples: chosen.samples,
                        rows: chosen.rows,
                    },
                }),
            ),
        onSuccess: async (run) => {
            await client.invalidateQueries({ queryKey: upstreamKeys.runs });
            await client.invalidateQueries({ queryKey: upstreamKeys.labelling(run.model) });
            await client.invalidateQueries({ queryKey: ["jobs"] });
            close();
            toast({
                title: `Labelling ${count(run.rows)} rows of ${run.model_name}`,
                description: `${run.name} answers them in the background; they land here for review.`,
                tone: "success",
            });
        },
    });
    const close = () => {
        onOpenChange(false);
        setDraft({ model: null, reference: null, samples: 3, rows: null });
        start.reset();
    };
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (ready) {
            start.mutate();
        }
    };
    const custom = models.data ?? [];
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
                    <DialogHeader>
                        <DialogTitle>Label rows with a reference model</DialogTitle>
                        <DialogDescription>
                            A reference model answers the rows of a model's dataset that have no
                            answer, with the model's instructions and answer format. Its answers
                            wait here for review, the uncertain ones first.
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows>
                        <FormRow id="label-model" label="Model" detail="Whose rows and prompt.">
                            <Select
                                value={draft.model ?? undefined}
                                onValueChange={(value) => set({ model: value ?? null, rows: null })}
                            >
                                <SelectTrigger id="label-model" className="w-72">
                                    <SelectValue placeholder="Pick a model" />
                                </SelectTrigger>
                                <SelectContent>
                                    {custom.map((item) => (
                                        <SelectItem key={item.key} value={item.key}>
                                            {item.name}
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </FormRow>
                        <FormRow
                            id="label-reference"
                            label="Reference model"
                            detail="Answers the rows."
                        >
                            {usable.length > 0 ? (
                                <Select
                                    value={reference === null ? undefined : String(reference)}
                                    onValueChange={(value) =>
                                        set({ reference: value ? Number(value) : null })
                                    }
                                >
                                    <SelectTrigger id="label-reference" className="w-72">
                                        <SelectValue placeholder="Pick a reference model" />
                                    </SelectTrigger>
                                    <SelectContent>
                                        {usable.map((item) => (
                                            <SelectItem key={item.id} value={String(item.id)}>
                                                <span className="flex items-center gap-2">
                                                    <ProviderMark provider={item.provider} />
                                                    {item.name}
                                                </span>
                                            </SelectItem>
                                        ))}
                                    </SelectContent>
                                </Select>
                            ) : (
                                <span className="text-muted-foreground">
                                    {"No reference model is ready. "}
                                    {can.admin ? (
                                        <Link
                                            href={SETTINGS_PATH}
                                            className="text-primary hover:underline"
                                        >
                                            Add one in Settings
                                        </Link>
                                    ) : (
                                        "An admin adds them under Settings › Reference models."
                                    )}
                                </span>
                            )}
                        </FormRow>
                        <FormRow
                            id="label-samples"
                            label="Ask each row"
                            detail="3 times finds unsure rows."
                            tip="Asked three times, the answer most of them gave is suggested, and rows whose answers differ come first in the review queue. It costs three times as much."
                        >
                            <RadioGroup
                                value={String(draft.samples)}
                                onValueChange={(value) => set({ samples: Number(value) })}
                                aria-label="Ask each row"
                                className="flex gap-6"
                            >
                                {[3, 1].map((samples) => (
                                    <Label
                                        key={samples}
                                        className="flex items-center gap-2 font-normal"
                                    >
                                        <RadioGroupItem value={String(samples)} />
                                        {samples === 1 ? "Once" : "3 times"}
                                    </Label>
                                ))}
                            </RadioGroup>
                        </FormRow>
                        <FormRow
                            id="label-rows"
                            label="Rows"
                            detail={
                                plan
                                    ? `Up to ${count(Math.min(plan.ready, plan.most_rows))}.`
                                    : "Pick a model first."
                            }
                        >
                            <FormControl width="short">
                                <NumberField
                                    id="label-rows"
                                    min={1}
                                    max={
                                        plan ? Math.max(1, Math.min(plan.ready, plan.most_rows)) : 1
                                    }
                                    step={1}
                                    disabled={!plan || plan.ready === 0}
                                    value={
                                        draft.rows ??
                                        (plan ? Math.min(plan.ready, plan.most_rows) : null)
                                    }
                                    onValueChange={(rows) => set({ rows: rows ?? null })}
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    {draft.model && labelling.data && (
                        <p className={plan ? "text-muted-foreground" : "text-destructive"}>
                            {plan ? planText(plan) : labelling.data.plan_refusal}
                        </p>
                    )}
                    {plan && plan.ready > 0 && (
                        <WhatIsSent model={modelName} plan={plan} estimate={estimate.data} />
                    )}
                    <ErrorLine error={labelling.error ?? estimate.error ?? start.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={!ready || !estimate.data}
                            loading={start.isPending}
                        >
                            <IconTags aria-hidden="true" />
                            Start labelling
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function LabelRowsButton() {
    const [open, setOpen] = useState(false);
    const references = useReferenceModels();
    const refusal = references.data?.refusal ?? null;
    const label = (
        <>
            <IconTags aria-hidden="true" />
            Label rows
        </>
    );
    if (refusal) {
        return (
            <BlockedButton reason={refusal} variant="outline">
                {label}
            </BlockedButton>
        );
    }
    return (
        <>
            <Button variant="outline" onClick={() => setOpen(true)}>
                {label}
            </Button>
            <LabelDialog open={open} onOpenChange={setOpen} />
        </>
    );
}

function runText(run: LabellingRunInfo): string {
    const rows = `${count(run.rows)} ${run.rows === 1 ? "row" : "rows"} of ${run.model_name}`;
    if (isLabelling(run)) {
        return `${run.name} is labelling ${rows}`;
    }
    if (run.status === "failed") {
        return `${run.name} could not label ${rows}: ${run.error ?? "the run failed"}`;
    }
    const uncertain = run.uncertain ? `, ${count(run.uncertain)} uncertain` : "";
    const cost = run.cost ? ` · ${money(run.cost.total, run.cost.currency)} at list price` : "";
    const stayed = run.inside_network ? ` · ${INSIDE_NETWORK.toLowerCase()}` : "";
    return `${run.name} labelled ${count(run.labelled ?? 0)} of ${rows}${uncertain}${cost}${stayed}`;
}

const STATES: Record<
    LabellingRunInfo["status"],
    { label: string; variant: "info" | "success" | "destructive" }
> = {
    labelling: { label: "Labelling", variant: "info" },
    ready: { label: "Done", variant: "success" },
    failed: { label: "Failed", variant: "destructive" },
};

export function LabellingRuns() {
    const runs = useLabellingRuns();
    const shown = (runs.data ?? []).slice(0, SHOWN_RUNS);
    if (shown.length === 0) {
        return null;
    }
    return (
        <ul className="flex flex-col divide-y rounded-md border bg-card">
            {shown.map((run) => (
                <li key={run.id} className="flex min-h-11 items-center gap-3 px-3 py-1.5">
                    <ProviderMark provider={run.provider} />
                    <Badge variant={STATES[run.status].variant}>{STATES[run.status].label}</Badge>
                    <span className="min-w-0 flex-1 truncate tabular-nums" title={runText(run)}>
                        {runText(run)}
                    </span>
                    {run.job_id !== null && (
                        <Button asChild variant="outline">
                            <Link href={jobPageHref(run.job_id)}>
                                <IconArrowRight aria-hidden="true" />
                                Job
                            </Link>
                        </Button>
                    )}
                </li>
            ))}
        </ul>
    );
}
