import { IconCubePlus, IconPlus, IconUpload } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import { useRouter, useRouterState } from "@tanstack/react-router";
import { Button, PickDialog, Select, SelectTrigger, SelectValue, useToast } from "obp-ui";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { type CatalogEntry, type DatasetSummary, type ModelRow, api, unwrap } from "~/api/client";
import { useDatasetVersions } from "~/api/dataQueries";
import { useAllModels, useCatalog, useDatasets } from "~/api/queries";
import { CreateLayout } from "~/components/CreateLayout";
import { useDatasetOptions } from "~/components/DatasetOptions";
import { FormControl, FormError, FormHint, FormRow, FormRows } from "~/components/FormRows";
import { InstructionsField } from "~/components/InstructionsField";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, Page, Section, errorMessage } from "~/components/Section";
import { SkeletonText } from "~/components/Skeletons";
import { type Identity, NameAvatarField, newIdentity } from "~/components/avatar/NameAvatarField";
import { avatarBody } from "~/components/avatar/avatarSvg";
import { generateName } from "~/lib/avatarNames";
import { count } from "~/lib/format";
import { modelPageHref, trainHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { bytes } from "~/lib/time";
import { SampleOffer, type SampleRequest, overLimitOf, useOverLimit } from "../data/SampleOffer";
import {
    AddModelNotices,
    AddModelSummary,
    Formats,
    Licence,
    needsLicence,
    servesOnlyOf,
} from "./AddModelSummary";
import { ApiNameHint } from "./ApiNameHint";
import { BasePicker, type PickerTab } from "./BasePicker";
import { type ImportPick, type SourcePlan, useSourcePlan } from "./BaseSource";
import { BaseSummary, baseStateHint, diskBlocks, diskNeed } from "./BaseSummary";
import {
    BLANK_OUTPUT,
    OUTPUT_DETAIL_ID,
    OutputField,
    outputBody,
    outputProblem,
    suggestedDraft,
    useOutputSuggestion,
} from "./OutputField";
import { UploadDatasetDialog } from "./UploadDatasetDialog";
import {
    type BaseOption,
    baseOptionFor,
    catalogueOption,
    recommend,
    servesOnly,
} from "./baseOptions";
import { useModelsRefresh } from "./dialogs";
import { isTaken, takenNames } from "./names";

type Problems = {
    model?: string;
    dataset?: string;
    output?: string;
    name?: string;
    licence?: string;
};

const PROBLEM_ORDER: (keyof Problems)[] = ["model", "licence", "name", "dataset", "output"];

const FIELD_IDS: Record<keyof Problems, string> = {
    model: "base-model",
    dataset: "create-dataset",
    output: OUTPUT_DETAIL_ID,
    name: "create-name",
    licence: "create-licence",
};

const NO_DATA = "no-data";

type Picked =
    | { kind: "base"; key: string }
    | { kind: "catalogue"; id: string; variant: string }
    | { kind: "import"; text: string; connection: number | null };

type Search = {
    base?: string;
    source?: string;
    model?: string;
    variant?: string;
    dataset?: string;
    data?: string | number;
};

function trainsOn(params: Search, dataset: string | null): number | null {
    const data = Number(params.data);
    return params.data !== undefined && Number.isInteger(data) && dataset === String(params.dataset)
        ? data
        : null;
}

function TrainsOnNote({ slug, data }: { slug: string | null; data: number | null }) {
    const versions = useDatasetVersions(slug ?? "", data !== null);
    const number = versions.data?.find((item) => item.id === data)?.number;
    if (data === null || number === undefined || number === null) {
        return null;
    }
    return <FormHint>{`After creating, Train opens with v${number} picked.`}</FormHint>;
}

function initialPick(params: Search): Picked | null {
    if (params.model) {
        return {
            kind: "catalogue",
            id: String(params.model),
            variant: params.variant ? String(params.variant) : "",
        };
    }
    return params.base ? { kind: "base", key: String(params.base) } : null;
}

function chosenOption(
    current: Picked | null,
    entries: CatalogEntry[],
    rows: ModelRow[],
): BaseOption | null {
    if (current?.kind === "base") {
        return baseOptionFor(current.key, entries, rows);
    }
    if (current?.kind === "catalogue") {
        const entry = entries.find((item) => item.id === current.id);
        return entry ? catalogueOption(entry, current.variant || undefined) : null;
    }
    return null;
}

function heldOutOf(dataset: DatasetSummary | null): number | null {
    const counts = dataset?.dataset_version?.counts ?? dataset?.splits ?? null;
    return counts ? (counts.eval ?? 0) : null;
}

function rowsMeta(dataset: DatasetSummary): string | null {
    const sample = dataset.dataset_version?.sample;
    if (sample) {
        return `${count(sample.rows)} of ${count(sample.total)} rows sampled`;
    }
    return dataset.rows === null ? null : `${count(dataset.rows)} rows`;
}

function datasetMeta(dataset: DatasetSummary): string {
    const number = dataset.dataset_version?.number;
    return [rowsMeta(dataset), number ? `v${number}` : "no version"].filter(Boolean).join(" · ");
}

function outcomeOf(dataset: DatasetSummary | null, noData: boolean): string {
    const heldOut = heldOutOf(dataset);
    if (noData) {
        return "Creates v0, the untrained baseline, not scored until it has data";
    }
    return heldOut === null
        ? "Creates v0, the untrained baseline"
        : `Creates v0, the untrained baseline, scored on ${count(heldOut)} held-out rows`;
}

function DatasetPicker({
    value,
    datasets,
    invalid,
    onChange,
    onUpload,
}: {
    value: string | null;
    datasets: DatasetSummary[];
    invalid: boolean;
    onChange: (slug: string) => void;
    onUpload: () => void;
}) {
    const options = useDatasetOptions(datasets, (dataset) => ({
        meta: datasetMeta(dataset),
        disabled: Boolean(dataset.dataset_version?.too_few_rows),
        description: dataset.dataset_version?.too_few_rows ?? undefined,
    }));
    return (
        <PickDialog
            id="create-dataset"
            title="Choose a dataset"
            value={value}
            placeholder="Pick a dataset"
            invalid={invalid}
            onChange={onChange}
            empty="No dataset matches."
            actions={(close) => (
                <Button
                    variant="outline"
                    onClick={() => {
                        close();
                        onUpload();
                    }}
                >
                    <IconUpload />
                    Upload new
                </Button>
            )}
            options={[{ value: NO_DATA, label: "No data yet", meta: "add it later" }, ...options]}
        />
    );
}

export function AddModelPage() {
    const router = useRouter();
    const refresh = useModelsRefresh();
    const toast = useToast();
    const params = useRouterState({ select: (state) => state.location.search as Search });
    const models = useAllModels();
    const catalog = useCatalog();
    const datasets = useDatasets();
    const [picked, setPicked] = useState<Picked | null>(() => initialPick(params));
    const [accepted, setAccepted] = useState(false);
    const [open, setOpen] = useState(params.source === "import");
    const [tab, setTab] = useState<PickerTab>(params.source === "import" ? "imports" : "catalogue");
    const [pickedDataset, setDataset] = useState<string | null>(
        params.dataset === undefined ? null : String(params.dataset),
    );
    const entries = catalog.data?.entries ?? [];
    const rows = models.data ?? [];
    const datasetList = datasets.data ?? [];
    const noDatasets = datasets.isSuccess && datasetList.length === 0;
    const dataset = pickedDataset ?? (noDatasets ? NO_DATA : null);
    const noData = dataset === NO_DATA;
    const [instructions, setInstructions] = useState("");
    const chosenDataset = datasetList.find((item) => item.slug === dataset) ?? null;
    const chosenSlug = chosenDataset?.slug ?? null;
    const [uploading, setUploading] = useState(false);
    const suggestion = useOutputSuggestion(chosenSlug);
    const [output, setOutput] = useState(BLANK_OUTPUT);
    const [outputPicked, setOutputPicked] = useState(false);
    useEffect(() => {
        if (chosenSlug && suggestion.data && output.dataset !== chosenSlug) {
            const found = suggestedDraft(chosenSlug, suggestion.data);
            setOutput(outputPicked ? { ...found, choice: output.choice } : found);
        }
    }, [chosenSlug, suggestion.data, output.dataset, output.choice, outputPicked]);
    const changeOutput = (next: typeof output) => {
        if (next.choice !== output.choice) {
            setOutputPicked(true);
        }
        setOutput(next);
    };
    const pickDataset = (next: string) => {
        setDataset(next);
        if (next === NO_DATA) {
            setOutput((draft) => ({ ...draft, dataset: NO_DATA, suggested: null, basis: null }));
        }
    };
    const outputPending =
        chosenSlug !== null && output.dataset !== chosenSlug && !suggestion.isError;
    const picks = recommend(entries, rows, "general");
    const top = picks.here[0] ?? picks.unchecked[0] ?? picks.more[0];
    const fallback: Picked | null = top?.entry
        ? { kind: "catalogue", id: top.entry.id, variant: top.variant?.id ?? "" }
        : null;
    const current = picked ?? fallback;
    const option = chosenOption(current, entries, rows);
    const plan = useSourcePlan({
        text: option?.entry ? option.entry.id : current?.kind === "import" ? current.text : "",
        variant: option?.variant?.id ?? "",
        accepted,
        connection: current?.kind === "import" ? current.connection : null,
    });
    const need = diskNeed(option, plan, catalog.data?.store_free_bytes);
    const choose = (next: Picked) => {
        setPicked(next);
        setAccepted(false);
        setOpen(false);
    };
    const pick = (chosen: BaseOption) =>
        choose(
            chosen.entry
                ? { kind: "catalogue", id: chosen.entry.id, variant: chosen.variant?.id ?? "" }
                : { kind: "base", key: chosen.baseKey ?? "" },
        );
    const importPick = (found: ImportPick) => {
        if (found.kind === "catalogue") {
            choose({ kind: "catalogue", id: found.entry.id, variant: found.variant });
            setAccepted(found.accepted);
            return;
        }
        choose({ kind: "import", text: found.text, connection: found.connection });
    };
    const [created, setCreated] = useState<string | null>(null);
    const taken = takenNames(rows.filter((row) => row.key !== created));
    const nameTaken = (candidate: string) => isTaken(candidate, taken);
    const [identity, setIdentity] = useState<Identity>(() => newIdentity(nameTaken));
    const firstName = useRef(identity.name);
    const loaded = models.isSuccess;
    useEffect(() => {
        if (loaded && identity.name === firstName.current && isTaken(identity.name, taken)) {
            const fresh = generateName((candidate) => isTaken(candidate, taken));
            firstName.current = fresh;
            setIdentity((current) => ({ ...current, name: fresh }));
        }
    }, [loaded, identity.name, taken]);
    const name = identity.name;
    const nameTouched = name !== firstName.current;
    const [attempted, setAttempted] = useState(false);
    const cancel = () => router.history.push(modelsHref());
    const resolvedBase = useRef<string | null>(null);
    const add = useMutation({
        mutationFn: async ({ slug, sample }: { slug: string; sample?: SampleRequest }) => {
            const baseModel =
                option?.kind === "local" && option.baseKey
                    ? option.baseKey
                    : sample && resolvedBase.current !== null
                      ? resolvedBase.current
                      : await plan.run();
            resolvedBase.current = baseModel;
            return unwrap(
                api.POST("/api/models", {
                    body: {
                        name: name.trim(),
                        base_model: baseModel || null,
                        ...outputBody(output),
                        dataset: slug === NO_DATA ? null : slug,
                        instructions: instructions.trim() || null,
                        avatar: avatarBody(identity.avatar),
                        sample: sample ?? null,
                    },
                }),
            );
        },
        onError: (error) => {
            if (overLimitOf(error)) {
                toast({
                    title: "The dataset has more rows than the limit",
                    description: "Take a random sample under Dataset to create the model.",
                    tone: "warning",
                });
                return;
            }
            toast({
                title: "The model was not created",
                description: errorMessage(error),
                tone: "destructive",
            });
        },
        onSuccess: async (model) => {
            setCreated(model.slug);
            await refresh();
            toast({
                title: "Model created",
                description: need
                    ? `${model.name}. ${need.verb === "import" ? "Importing" : "Downloading"} ${option?.name ?? "the base model"} (${bytes(need.size)}) first.`
                    : servesOnly(option)
                      ? `${model.name}. Its base serves but can't be fine-tuned.`
                      : model.dataset
                        ? `${model.name}: v0 is being scored.`
                        : `${model.name}: add test examples or a dataset to score v0.`,
                tone: "success",
            });
            const data = trainsOn(params, model.dataset ?? null);
            router.history.push(
                data === null ? modelPageHref(model.slug) : trainHref(model.slug, { data }),
            );
        },
    });
    const baseReady =
        (option?.kind === "local" ? Boolean(option.baseKey) : plan.ready) && !diskBlocks(need);
    const finalName = name.trim();
    const changeVariant = (variant: string) => {
        if (option?.entry) {
            setPicked({ kind: "catalogue", id: option.entry.id, variant });
            setAccepted(false);
        }
    };
    const licencePending = needsLicence(plan) && !plan.blocked && !accepted;
    const problems: Problems = {
        model:
            !option && current?.kind !== "import"
                ? "Pick a base model."
                : plan.blocked && !plan.installedKey
                  ? plan.blocked
                  : diskBlocks(need)
                    ? "Not enough disk space for this model. Free some space or pick a smaller one."
                    : current?.kind === "import" && !plan.ready && !licencePending
                      ? "Check the import location first."
                      : undefined,
        dataset: !dataset
            ? "Pick a dataset, or No data yet to add it later."
            : noData
              ? undefined
              : datasets.isSuccess && !chosenDataset
                ? `No dataset called ${dataset}. Pick another.`
                : (chosenDataset?.dataset_version?.too_few_rows ?? undefined),
        output: outputProblem(output),
        name: !finalName
            ? "Name the model."
            : !/[A-Za-z0-9]/.test(finalName)
              ? "Use at least one letter or number."
              : isTaken(finalName, taken)
                ? `A model called ${finalName} already exists. Pick another name.`
                : undefined,
        licence: licencePending ? "Accept the licence to download this model." : undefined,
    };
    const blocked = PROBLEM_ORDER.map((field) => problems[field]).filter((text): text is string =>
        Boolean(text),
    );
    const ready = baseReady && blocked.length === 0 && (Boolean(chosenDataset) || noData);
    const checking = attempted && created === null;
    const shown = checking ? blocked : [];
    const shownFor = (field: keyof Problems) => (checking ? problems[field] : undefined);
    const submit = () => {
        if (add.isPending || outputPending) {
            return;
        }
        if (!ready || !(chosenDataset || noData)) {
            setAttempted(true);
            const first = PROBLEM_ORDER.find((field) => problems[field]);
            if (first) {
                document.getElementById(FIELD_IDS[first])?.focus();
            }
            return;
        }
        add.mutate({ slug: chosenDataset?.slug ?? NO_DATA });
    };
    const shortcut = (event: KeyboardEvent<HTMLFormElement>) => {
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
            event.preventDefault();
            submit();
        }
    };
    const overLimit = useOverLimit(add.error, add.isPending && Boolean(add.variables?.sample));
    const over = add.variables?.slug === chosenSlug ? overLimit : null;
    const outcome = outcomeOf(chosenDataset, noData);
    const form = (
        <>
            <Section title="Model">
                <FormRows labels="narrow">
                    <FormRow id="base-model" label="Base model" align="start">
                        <FormControl width="wide">
                            <BasePicker
                                value={{
                                    option,
                                    importText: current?.kind === "import" ? current.text : null,
                                }}
                                catalog={catalog.data}
                                models={rows}
                                picks={picks}
                                open={open}
                                onOpenChange={setOpen}
                                tab={tab}
                                onTabChange={setTab}
                                onPick={pick}
                                onImport={importPick}
                            />
                            <FormatChoice plan={plan} option={option} onVariant={changeVariant} />
                            {catalog.isLoading ? (
                                <SkeletonText
                                    label="Loading the catalogue"
                                    lines={1}
                                    className="text-sm"
                                />
                            ) : (
                                <BaseHint
                                    text={baseStateHint(option, need, current?.kind === "import")}
                                />
                            )}
                            <ErrorLine error={catalog.error} onRetry={catalog.refetch} />
                            <BaseSummary option={option} plan={plan} />
                            <FormError text={shownFor("model")} />
                            <AddModelNotices
                                option={option}
                                plan={plan}
                                need={need}
                                catalog={catalog.data}
                                onVariant={changeVariant}
                                onPickAnother={() => setOpen(true)}
                            />
                        </FormControl>
                    </FormRow>
                    {option?.entry && needsLicence(plan) && (
                        <FormRow label="Licence" align="start">
                            <FormControl width="wide">
                                <div className="pt-1.5">
                                    <Licence
                                        id="create-licence"
                                        option={option}
                                        plan={plan}
                                        accepted={accepted}
                                        onAccepted={setAccepted}
                                    />
                                </div>
                                <FormError text={shownFor("licence")} />
                            </FormControl>
                        </FormRow>
                    )}
                    <FormRow id="create-name" label="Name" align="start">
                        <FormControl width="wide">
                            <NameAvatarField
                                id="create-name"
                                value={identity}
                                onChange={setIdentity}
                                taken={nameTaken}
                                error={
                                    (nameTouched || attempted) && created === null
                                        ? problems.name
                                        : undefined
                                }
                            >
                                <ApiNameHint name={name} />
                            </NameAvatarField>
                        </FormControl>
                    </FormRow>
                </FormRows>
            </Section>
            <Section title="Data">
                <FormRows labels="narrow">
                    <FormRow
                        id="create-dataset"
                        label="Dataset"
                        align={over || trainsOn(params, dataset) !== null ? "start" : undefined}
                    >
                        <FormControl width="wide">
                            <DatasetPicker
                                value={dataset}
                                datasets={datasetList}
                                invalid={Boolean(shownFor("dataset"))}
                                onChange={pickDataset}
                                onUpload={() => setUploading(true)}
                            />
                            <TrainsOnNote slug={dataset} data={trainsOn(params, dataset)} />
                            <ErrorLine error={datasets.error} onRetry={datasets.refetch} />
                            {over && chosenSlug && (
                                <SampleOffer
                                    subject="dataset"
                                    total={over.total_rows}
                                    limit={over.row_limit}
                                    pending={add.isPending}
                                    onTake={(sample) => add.mutate({ slug: chosenSlug, sample })}
                                />
                            )}
                            <UploadDatasetDialog
                                open={uploading}
                                datasets={datasetList}
                                onOpenChange={setUploading}
                                onCreated={setDataset}
                            />
                            <FormError text={shownFor("dataset")} />
                        </FormControl>
                    </FormRow>
                    <OutputField
                        draft={output}
                        loading={Boolean(chosenDataset) && suggestion.isLoading}
                        waiting={!chosenDataset && !noData}
                        error={shownFor("output")}
                        onChange={changeOutput}
                    />
                    <InstructionsRow value={instructions} onChange={setInstructions} />
                </FormRows>
            </Section>
        </>
    );
    return (
        <Page>
            <PageHeader
                title="Add model"
                caption={
                    noData
                        ? "Pick a base model and your data. v0, the untrained base, is scored once it has data."
                        : "Pick a base model and your data. v0, the untrained base, is scored first."
                }
                crumbs={[{ label: "Models", href: modelsHref() }, { label: "Add model" }]}
            />
            <CreateLayout
                form={form}
                summary={
                    <AddModelSummary
                        option={option}
                        plan={plan}
                        need={need}
                        free={catalog.data?.store_free_bytes}
                        catalog={catalog.data}
                    />
                }
                submit={
                    <>
                        <IconCubePlus />
                        Create model
                    </>
                }
                disabled={outputPending || shown.length > 0}
                loading={add.isPending}
                status={
                    shown.length > 1
                        ? `Fix the ${shown.length} fields marked in red`
                        : (shown[0] ?? outcome)
                }
                problem={shown.length > 0}
                onSubmit={submit}
                onCancel={cancel}
                onKeyDown={shortcut}
            />
        </Page>
    );
}

function BaseHint({ text }: { text: string | null }) {
    return text ? <FormHint>{text}</FormHint> : null;
}

function FormatChoice({
    plan,
    option,
    onVariant,
}: {
    plan: SourcePlan;
    option: BaseOption | null;
    onVariant: (variant: string) => void;
}) {
    if (plan.target.kind === "catalogue" && plan.variant) {
        return (
            <Formats
                plan={plan}
                variant={plan.variant}
                servesOnly={servesOnlyOf(option, plan)}
                onVariant={onVariant}
            />
        );
    }
    return (
        <Select disabled>
            <SelectTrigger aria-label="Format" className="w-full tabular-nums">
                <SelectValue
                    placeholder={
                        option ? (
                            <Formats
                                plan={plan}
                                variant={option.variant ?? null}
                                servesOnly={servesOnlyOf(option, plan)}
                                onVariant={onVariant}
                            />
                        ) : (
                            "Format"
                        )
                    }
                />
            </SelectTrigger>
        </Select>
    );
}

function InstructionsRow({ value, onChange }: { value: string; onChange: (next: string) => void }) {
    const [open, setOpen] = useState(value.trim() !== "");
    return (
        <FormRow
            id="create-instructions"
            label="Instructions"
            align="start"
            tip="The system prompt version 0 answers with. Left empty, the task's default."
        >
            <FormControl width="wide">
                {open ? (
                    <InstructionsField
                        id="create-instructions"
                        autoFocus={value.trim() === ""}
                        value={value}
                        placeholder="Read the support ticket and answer with the team that handles it."
                        onChange={onChange}
                    />
                ) : (
                    <div>
                        <Button type="button" variant="outline" onClick={() => setOpen(true)}>
                            <IconPlus />
                            Add instructions
                        </Button>
                    </div>
                )}
                <FormHint>Optional: left out, the task's default is used.</FormHint>
            </FormControl>
        </FormRow>
    );
}
