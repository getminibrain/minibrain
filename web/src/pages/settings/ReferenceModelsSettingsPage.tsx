import {
    IconDeviceFloppy,
    IconPencil,
    IconPlayerPlay,
    IconPlus,
    IconScale,
    IconShieldCheck,
    IconTrash,
    IconX,
} from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    ConfirmDialog,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    EmptyState,
    Input,
    Link,
    NumberField,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, succeed, unwrap } from "~/api/client";
import {
    DEFAULT_URLS,
    MODEL_EXAMPLES,
    PROVIDER_LABELS,
    type ReferenceModelBody,
    type ReferenceModelInfo,
    type ReferenceProvider,
    referenceKeys,
    useReferenceModels,
} from "~/api/referenceQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { StatusText } from "~/components/models/StatusText";
import { listPrices } from "~/lib/references";
import { ProviderMark } from "~/pages/models/detail/evaluation/references";
import { REFERENCE_MODELS } from "~/pages/settings/settingsIndex";
import { UpstreamRoutesSection } from "./UpstreamRoutes";

const SECURITY_PATH = "/settings/security#reference-models";
const PROVIDERS = Object.keys(PROVIDER_LABELS) as ReferenceProvider[];

type Draft = {
    name: string;
    provider: ReferenceProvider;
    base_url: string;
    model: string;
    input_price: number;
    output_price: number;
    key: string;
    replacing: boolean;
};

const EMPTY: Draft = {
    name: "",
    provider: "openai",
    base_url: "",
    model: "",
    input_price: 0,
    output_price: 0,
    key: "",
    replacing: true,
};

function draftOf(reference: ReferenceModelInfo): Draft {
    const own = DEFAULT_URLS[reference.provider] === reference.base_url;
    return {
        name: reference.name,
        provider: reference.provider,
        base_url: own ? "" : reference.base_url,
        model: reference.model,
        input_price: reference.input_price,
        output_price: reference.output_price,
        key: "",
        replacing: !reference.key_set,
    };
}

function bodyOf(draft: Draft): ReferenceModelBody {
    return {
        name: draft.name,
        provider: draft.provider,
        base_url: draft.base_url.trim() || null,
        model: draft.model,
        input_price: draft.input_price,
        output_price: draft.output_price,
        key: draft.key.trim() || null,
    };
}

function useRefresh() {
    const client = useQueryClient();
    return () =>
        Promise.all([
            client.invalidateQueries({ queryKey: referenceKeys.models }),
            client.invalidateQueries({ queryKey: ["system", "install"] }),
        ]);
}

function CheckLine({ ok, message }: { ok: boolean; message: string }) {
    return (
        <p>
            <StatusText tone={ok ? "success" : "destructive"}>
                {ok ? "Answered" : "Did not answer"}
            </StatusText>
            <span className="ml-2 text-muted-foreground">{message}</span>
        </p>
    );
}

function KeyRow({
    draft,
    saved,
    set,
}: {
    draft: Draft;
    saved: boolean;
    set: (patch: Partial<Draft>) => void;
}) {
    if (saved && !draft.replacing) {
        return (
            <FormRow label="API key" detail="Write-only.">
                <StatusText tone="success">Set</StatusText>
                <Button type="button" variant="outline" onClick={() => set({ replacing: true })}>
                    Replace
                </Button>
            </FormRow>
        );
    }
    return (
        <FormRow
            id="reference-key"
            label="API key"
            detail={saved ? "Replaces the saved key." : "Write-only."}
            tip="Encrypted on this server with the install's master key and never shown again."
        >
            <FormControl width="wide">
                <Input
                    id="reference-key"
                    type="password"
                    autoComplete="off"
                    value={draft.key}
                    onChange={(event) => set({ key: event.target.value })}
                />
            </FormControl>
        </FormRow>
    );
}

function PriceRow({
    id,
    label,
    value,
    currency,
    onChange,
}: {
    id: string;
    label: string;
    value: number;
    currency: string;
    onChange: (value: number) => void;
}) {
    return (
        <FormRow
            id={id}
            label={label}
            detail="List price"
            tip="The provider's price per 1M tokens, shown as the reference model's cost beside your own model's."
        >
            <FormControl width="short">
                <NumberField
                    id={id}
                    min={0}
                    step={0.01}
                    value={value}
                    unit={`${currency} / 1M tokens`}
                    format={{ minimumFractionDigits: 2, maximumFractionDigits: 4 }}
                    onValueChange={(next) => onChange(next ?? 0)}
                />
            </FormControl>
        </FormRow>
    );
}

function ReferenceForm({
    editing,
    currency,
    onDone,
}: {
    editing: ReferenceModelInfo | null;
    currency: string;
    onDone: () => void;
}) {
    const refresh = useRefresh();
    const [draft, setDraft] = useState<Draft>(() => (editing ? draftOf(editing) : EMPTY));
    const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));
    const test = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/reference-models/test", {
                    body: { ...bodyOf(draft), id: editing?.id ?? null },
                }),
            ),
    });
    const save = useMutation({
        mutationFn: () =>
            editing
                ? unwrap(
                      api.PUT("/api/reference-models/{reference_id}", {
                          params: { path: { reference_id: editing.id } },
                          body: bodyOf(draft),
                      }),
                  )
                : unwrap(api.POST("/api/reference-models", { body: bodyOf(draft) })),
        onSuccess: async () => {
            await refresh();
            onDone();
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    const compatible = draft.provider === "openai_compatible";
    return (
        <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
            <FormRows>
                <FormRow id="reference-name" label="Name" detail="Shown beside your versions.">
                    <FormControl width="text">
                        <Input
                            id="reference-name"
                            value={draft.name}
                            placeholder="GPT-5 mini"
                            onChange={(event) => set({ name: event.target.value })}
                        />
                    </FormControl>
                </FormRow>
                <FormRow id="reference-provider" label="Provider">
                    <Select
                        value={draft.provider}
                        onValueChange={(provider) =>
                            set({ provider: (provider ?? "openai") as ReferenceProvider })
                        }
                    >
                        <SelectTrigger id="reference-provider" className="w-56">
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            {PROVIDERS.map((provider) => (
                                <SelectItem key={provider} value={provider}>
                                    {PROVIDER_LABELS[provider]}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                </FormRow>
                <FormRow id="reference-model" label="Model ID" detail="As the provider names it.">
                    <FormControl width="text">
                        <Input
                            id="reference-model"
                            className="font-mono"
                            spellCheck={false}
                            value={draft.model}
                            placeholder={MODEL_EXAMPLES[draft.provider]}
                            onChange={(event) => set({ model: event.target.value })}
                        />
                    </FormControl>
                </FormRow>
                <FormRow
                    id="reference-url"
                    label="Base URL"
                    detail={compatible ? "Required." : "Empty for the provider's API."}
                    tip={
                        compatible
                            ? "Any server that speaks the OpenAI chat completions API, such as vLLM or a gateway."
                            : "Set it only to reach the provider through a proxy or a regional endpoint."
                    }
                >
                    <FormControl width="wide">
                        <Input
                            id="reference-url"
                            className="font-mono"
                            spellCheck={false}
                            value={draft.base_url}
                            placeholder={DEFAULT_URLS[draft.provider] || "https://llm.internal/v1"}
                            onChange={(event) => set({ base_url: event.target.value })}
                        />
                    </FormControl>
                </FormRow>
                <KeyRow draft={draft} saved={Boolean(editing?.key_set)} set={set} />
                <PriceRow
                    id="reference-input-price"
                    label="Input price"
                    value={draft.input_price}
                    currency={currency}
                    onChange={(input_price) => set({ input_price })}
                />
                <PriceRow
                    id="reference-output-price"
                    label="Output price"
                    value={draft.output_price}
                    currency={currency}
                    onChange={(output_price) => set({ output_price })}
                />
            </FormRows>
            {test.data && <CheckLine ok={test.data.ok} message={test.data.message} />}
            <ErrorLine error={test.error ?? save.error} />
            <DialogFooter className="sm:justify-between">
                <Button
                    type="button"
                    variant="outline"
                    disabled={test.isPending}
                    onClick={() => test.mutate()}
                >
                    <IconPlayerPlay aria-hidden="true" />
                    {test.isPending ? "Testing…" : "Test"}
                </Button>
                <div className="flex flex-wrap items-center gap-2">
                    <Button type="button" variant="outline" onClick={onDone}>
                        <IconX aria-hidden="true" />
                        Cancel
                    </Button>
                    <Button type="submit" disabled={save.isPending || !draft.name.trim()}>
                        <IconDeviceFloppy aria-hidden="true" />
                        {save.isPending ? "Saving…" : editing ? "Save" : "Add reference model"}
                    </Button>
                </div>
            </DialogFooter>
        </form>
    );
}

function ReferenceRow({
    reference,
    currency,
    onEdit,
}: {
    reference: ReferenceModelInfo;
    currency: string;
    onEdit: () => void;
}) {
    const refresh = useRefresh();
    const path = { params: { path: { reference_id: reference.id } } };
    const test = useMutation({
        mutationFn: () => unwrap(api.POST("/api/reference-models/{reference_id}/test", path)),
    });
    const remove = useMutation({
        mutationFn: () => succeed(api.DELETE("/api/reference-models/{reference_id}", path)),
        onSuccess: refresh,
    });
    const runs = reference.runs === 1 ? "1 score" : `${reference.runs} scores`;
    return (
        <li className="flex flex-col gap-2 px-4 py-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2">
                        <ProviderMark provider={reference.provider} />
                        <span className="font-semibold">{reference.name}</span>
                        <Badge variant="neutral">{reference.provider_label}</Badge>
                    </span>
                    <span className="font-mono text-sm break-all text-muted-foreground">
                        {`${reference.model} at ${reference.base_url}`}
                    </span>
                    <span className="text-sm text-muted-foreground tabular-nums">
                        {`${listPrices(reference.input_price, reference.output_price, currency)} · ${runs}`}
                    </span>
                    {reference.problem && (
                        <StatusText tone="destructive" className="whitespace-normal">
                            {reference.problem}
                        </StatusText>
                    )}
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <Button
                        variant="outline"
                        disabled={test.isPending}
                        onClick={() => test.mutate()}
                    >
                        <IconPlayerPlay aria-hidden="true" />
                        {test.isPending ? "Testing…" : "Test"}
                    </Button>
                    <Button variant="outline" onClick={onEdit}>
                        <IconPencil aria-hidden="true" />
                        Edit
                    </Button>
                    <ConfirmDialog
                        trigger={
                            <Button variant="outline">
                                <IconTrash aria-hidden="true" />
                                Delete
                            </Button>
                        }
                        title={`Delete ${reference.name}?`}
                        description="Its encrypted key is removed. Scores it already made stay beside the versions."
                        confirmLabel="Delete"
                        destructive
                        onConfirm={() => remove.mutateAsync().catch(() => undefined)}
                    />
                </div>
            </div>
            {test.data && <CheckLine ok={test.data.ok} message={test.data.message} />}
            <ErrorLine error={test.error ?? remove.error} />
        </li>
    );
}

function PolicyLine({ refusal }: { refusal: string | null }) {
    if (!refusal) {
        return (
            <p className="text-sm text-muted-foreground">
                {"On. Builders can send a model's held-out rows to these providers. "}
                <Link href={SECURITY_PATH} className="text-primary hover:underline">
                    Change in Security
                </Link>
            </p>
        );
    }
    return (
        <p className="text-sm text-muted-foreground">
            {`${refusal}. `}
            <Link href={SECURITY_PATH} className="text-primary hover:underline">
                Open security settings
            </Link>
        </p>
    );
}

export function ReferenceModelsSettingsPage() {
    const references = useReferenceModels();
    const [editing, setEditing] = useState<ReferenceModelInfo | "new" | null>(null);
    const data = references.data;
    const list = data?.models ?? [];
    const currency = data?.currency ?? "USD";
    const add = (
        <>
            <IconPlus aria-hidden="true" />
            {REFERENCE_MODELS.models.settings.add.label}
        </>
    );
    return (
        <SettingsLayout
            title="Reference models"
            caption="Models from OpenAI, Anthropic, Google or any OpenAI-compatible API that your own models are scored against, that answer apps through upstream routes and that label rows. Off unless the Reference models policy is on."
            actions={
                data && !data.allowed ? (
                    <Button variant="outline" asChild>
                        <Link href={SECURITY_PATH}>
                            <IconShieldCheck aria-hidden="true" />
                            Open security settings
                        </Link>
                    </Button>
                ) : undefined
            }
        >
            <ErrorLine error={references.error} onRetry={references.refetch} />
            <SettingsSections>
                <SettingsSection
                    icon={IconScale}
                    anchor={REFERENCE_MODELS.models.anchor}
                    title={REFERENCE_MODELS.models.title}
                    description={
                        <div className="flex flex-col gap-2">
                            <span>
                                Each one's address must pass the network policy. Keys are
                                write-only.
                            </span>
                            {data && <PolicyLine refusal={data.refusal} />}
                        </div>
                    }
                    actions={
                        data?.allowed ? (
                            <Button onClick={() => setEditing("new")}>{add}</Button>
                        ) : (
                            <BlockedButton reason={data?.refusal ?? "Loading"}>{add}</BlockedButton>
                        )
                    }
                    flush
                >
                    <div className="min-h-64">
                        {data && list.length === 0 ? (
                            <EmptyState
                                variant="panel"
                                title="No reference models yet"
                                className="mx-0 mt-0 h-64 max-w-none rounded-none border-0"
                            >
                                Add GPT, Claude, Gemini or a model behind any OpenAI-compatible URL
                                with its key and list price. Builders then score it on a model's
                                held-out rows from its Evaluation tab.
                            </EmptyState>
                        ) : (
                            <ul className="flex flex-col divide-y">
                                {list.map((reference) => (
                                    <ReferenceRow
                                        key={reference.id}
                                        reference={reference}
                                        currency={currency}
                                        onEdit={() => setEditing(reference)}
                                    />
                                ))}
                            </ul>
                        )}
                    </div>
                </SettingsSection>
                {data && (
                    <UpstreamRoutesSection
                        references={list}
                        allowed={data.allowed}
                        refusal={data.refusal}
                    />
                )}
            </SettingsSections>
            <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
                <DialogContent className="sm:max-w-2xl">
                    <DialogHeader>
                        <DialogTitle>
                            {editing === null || editing === "new"
                                ? "New reference model"
                                : `Edit ${editing.name}`}
                        </DialogTitle>
                        <DialogDescription>
                            Test sends one short message, no data. The address must be allowed by
                            the network policy; the key is write-only.
                        </DialogDescription>
                    </DialogHeader>
                    {editing !== null && (
                        <ReferenceForm
                            key={editing === "new" ? "new" : editing.id}
                            editing={editing === "new" ? null : editing}
                            currency={currency}
                            onDone={() => setEditing(null)}
                        />
                    )}
                </DialogContent>
            </Dialog>
        </SettingsLayout>
    );
}
