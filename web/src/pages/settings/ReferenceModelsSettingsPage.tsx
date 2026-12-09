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
    NumberField,
    RowAction,
    RowActions,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, succeed, unwrap } from "~/api/client";
import {
    AUTH_LABELS,
    AWS_REGIONS,
    BEDROCK_MODELS,
    MODEL_EXAMPLES,
    PROVIDER_LABELS,
    PUBLIC_APIS,
    REGIONAL,
    type ReferenceAuth,
    type ReferenceModelBody,
    type ReferenceModelInfo,
    type ReferenceProvider,
    defaultUrl,
    referenceKeys,
    useReferenceModels,
} from "~/api/referenceQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SettingsLayout } from "~/components/SettingsLayout";
import { SettingsSection, SettingsSections } from "~/components/SettingsSection";
import { StatusText } from "~/components/models/StatusText";
import { DOCS_URL } from "~/components/navigation";
import { useCan } from "~/lib/access";
import { listPrices } from "~/lib/references";
import { ProviderMark } from "~/pages/models/detail/evaluation/references";
import { PoliciesError, PolicySection, usePolicyMap } from "~/pages/settings/PolicySections";
import { REFERENCE_MODELS } from "~/pages/settings/settingsIndex";
import { UpstreamRoutesSection } from "./UpstreamRoutes";
const PROVIDERS = Object.keys(PROVIDER_LABELS) as ReferenceProvider[];
const AUTHS = Object.keys(AUTH_LABELS) as ReferenceAuth[];

type Draft = {
    name: string;
    provider: ReferenceProvider;
    base_url: string;
    model: string;
    region: string;
    auth: ReferenceAuth;
    input_price: number;
    output_price: number;
    key: string;
    access_key_id: string;
    secret_access_key: string;
    session_token: string;
    inside_network: boolean;
    replacing: boolean;
};

const EMPTY: Draft = {
    name: "",
    provider: "openai",
    base_url: "",
    model: "",
    region: "",
    auth: "api_key",
    input_price: 0,
    output_price: 0,
    key: "",
    access_key_id: "",
    secret_access_key: "",
    session_token: "",
    inside_network: false,
    replacing: true,
};

function draftOf(reference: ReferenceModelInfo): Draft {
    const own = defaultUrl(reference.provider, reference.region) === reference.base_url;
    return {
        ...EMPTY,
        name: reference.name,
        provider: reference.provider,
        base_url: own ? "" : reference.base_url,
        model: reference.model,
        region: reference.region ?? "",
        auth: reference.auth,
        input_price: reference.input_price,
        output_price: reference.output_price,
        inside_network: reference.inside_network,
        replacing: !reference.key_set,
    };
}

function markable(draft: Draft): boolean {
    return !(PUBLIC_APIS.has(draft.provider) && !draft.base_url.trim());
}

function authOf(draft: Draft): ReferenceAuth {
    return REGIONAL.has(draft.provider) ? draft.auth : "api_key";
}

function bodyOf(draft: Draft): ReferenceModelBody {
    const auth = authOf(draft);
    const signed = auth === "access_key";
    const given = (value: string) => (signed ? value.trim() || null : null);
    return {
        name: draft.name,
        provider: draft.provider,
        base_url: draft.base_url.trim() || null,
        model: draft.model,
        region: REGIONAL.has(draft.provider) ? draft.region.trim() || null : null,
        auth,
        input_price: draft.input_price,
        output_price: draft.output_price,
        key: signed ? null : draft.key.trim() || null,
        access_key_id: given(draft.access_key_id),
        secret_access_key: given(draft.secret_access_key),
        session_token: given(draft.session_token),
        inside_network: markable(draft) && draft.inside_network,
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

const SEALED = "Encrypted on this server with the install's master key and never shown again.";
const BEARER = `Sent as a bearer token. ${SEALED} Its IAM identity needs bedrock-mantle:CallWithBearerToken and bedrock-mantle:CreateInference.`;

type SetDraft = (patch: Partial<Draft>) => void;

function SecretRow({
    id,
    label,
    detail,
    tip = SEALED,
    value,
    onChange,
}: {
    id: string;
    label: string;
    detail: string;
    tip?: string;
    value: string;
    onChange: (value: string) => void;
}) {
    return (
        <FormRow id={id} label={label} detail={detail} tip={tip}>
            <FormControl width="wide">
                <Input
                    id={id}
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    value={value}
                    onChange={(event) => onChange(event.target.value)}
                />
            </FormControl>
        </FormRow>
    );
}

function AccessKeyRows({ draft, detail, set }: { draft: Draft; detail: string; set: SetDraft }) {
    return (
        <>
            <SecretRow
                id="reference-access-key-id"
                label="Access key ID"
                detail={detail}
                value={draft.access_key_id}
                onChange={(access_key_id) => set({ access_key_id })}
            />
            <SecretRow
                id="reference-secret-access-key"
                label="Secret access key"
                detail="Write-only."
                value={draft.secret_access_key}
                onChange={(secret_access_key) => set({ secret_access_key })}
            />
            <SecretRow
                id="reference-session-token"
                label="Session token"
                detail="Optional, for temporary keys."
                tip="Temporary keys from AWS STS stop working when they expire; give new ones then."
                value={draft.session_token}
                onChange={(session_token) => set({ session_token })}
            />
        </>
    );
}

function KeyRow({
    draft,
    saved,
    set,
}: {
    draft: Draft;
    saved: ReferenceAuth | null;
    set: SetDraft;
}) {
    const auth = authOf(draft);
    const regional = REGIONAL.has(draft.provider);
    const label = regional ? AUTH_LABELS[auth] : "API key";
    if (saved === auth && !draft.replacing) {
        return (
            <FormRow label={label} detail="Write-only.">
                <StatusText tone="success">Set</StatusText>
                <Button type="button" variant="outline" onClick={() => set({ replacing: true })}>
                    Replace
                </Button>
            </FormRow>
        );
    }
    const detail = saved ? "Replaces the saved key." : "Write-only.";
    if (auth === "access_key") {
        return <AccessKeyRows draft={draft} detail={detail} set={set} />;
    }
    return (
        <SecretRow
            id="reference-key"
            label={label}
            detail={detail}
            tip={regional ? BEARER : SEALED}
            value={draft.key}
            onChange={(key) => set({ key })}
        />
    );
}

function BedrockRows({ draft, set }: { draft: Draft; set: SetDraft }) {
    return (
        <>
            <FormRow
                id="reference-region"
                label="Region"
                detail="Where Bedrock runs the model."
                tip="The AWS region of the endpoint. Requests signed with an access key are signed for it."
            >
                <FormControl width="short">
                    <Input
                        id="reference-region"
                        className="font-mono"
                        spellCheck={false}
                        list="aws-regions"
                        value={draft.region}
                        placeholder="us-east-1"
                        onChange={(event) => set({ region: event.target.value })}
                    />
                    <datalist id="aws-regions">
                        {AWS_REGIONS.map((region) => (
                            <option key={region} value={region} />
                        ))}
                    </datalist>
                </FormControl>
            </FormRow>
            <FormRow
                id="reference-auth"
                label="Authentication"
                tip="A Bedrock API key is sent as a bearer token. An access key signs each request with AWS Signature Version 4."
            >
                <FormControl width="text">
                    <Select
                        value={draft.auth}
                        onValueChange={(auth) =>
                            set({ auth: (auth ?? "api_key") as ReferenceAuth })
                        }
                    >
                        <SelectTrigger id="reference-auth" className="w-full">
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                            {AUTHS.map((auth) => (
                                <SelectItem key={auth} value={auth}>
                                    {AUTH_LABELS[auth]}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                </FormControl>
            </FormRow>
        </>
    );
}

const URL_HELP: Record<"compatible" | "regional" | "own", { detail: string; tip: string }> = {
    compatible: {
        detail: "Required.",
        tip: "Any server that speaks the OpenAI chat completions API, such as vLLM or a gateway.",
    },
    regional: {
        detail: "Empty for the regional one.",
        tip: "A VPC interface endpoint or an on-premises endpoint that serves the Bedrock Messages API, called instead of the regional one.",
    },
    own: {
        detail: "Empty for the provider's API.",
        tip: "Set it only to reach the provider through a proxy or a regional endpoint.",
    },
};

function UrlRow({ draft, set }: { draft: Draft; set: SetDraft }) {
    const regional = REGIONAL.has(draft.provider);
    const kind =
        draft.provider === "openai_compatible" ? "compatible" : regional ? "regional" : "own";
    const help = URL_HELP[kind];
    const placeholder =
        defaultUrl(draft.provider, draft.region.trim() || "us-east-1") || "https://llm.internal/v1";
    return (
        <FormRow
            id="reference-url"
            label={regional ? "Endpoint" : "Base URL"}
            detail={help.detail}
            tip={help.tip}
        >
            <FormControl width="wide">
                <Input
                    id="reference-url"
                    className="font-mono"
                    spellCheck={false}
                    value={draft.base_url}
                    placeholder={placeholder}
                    onChange={(event) => set({ base_url: event.target.value })}
                />
            </FormControl>
        </FormRow>
    );
}

function InsideRow({ draft, set }: { draft: Draft; set: SetDraft }) {
    return (
        <FormRow
            id="reference-inside"
            label="Inside your network"
            detail="A private endpoint."
            tip="Mark only an address inside your own network, such as a VPC endpoint or an on-premises endpoint. Pages that send data to this model then say the data stays inside your network."
            check={{
                checked: draft.inside_network,
                onCheckedChange: (inside_network) => set({ inside_network }),
            }}
        >
            <span className="text-sm text-muted-foreground">
                Your word; minibrain does not check it.
            </span>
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
    const regional = REGIONAL.has(draft.provider);
    const saved = editing?.key_set && editing.provider === draft.provider ? editing.auth : null;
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
                    <FormControl width="text">
                        <Select
                            value={draft.provider}
                            onValueChange={(provider) =>
                                set({ provider: (provider ?? "openai") as ReferenceProvider })
                            }
                        >
                            <SelectTrigger id="reference-provider" className="w-full">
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
                    </FormControl>
                </FormRow>
                <FormRow id="reference-model" label="Model ID" detail="As the provider names it.">
                    <FormControl width="text">
                        <Input
                            id="reference-model"
                            className="font-mono"
                            spellCheck={false}
                            value={draft.model}
                            list={regional ? "bedrock-models" : undefined}
                            placeholder={MODEL_EXAMPLES[draft.provider]}
                            onChange={(event) => set({ model: event.target.value })}
                        />
                        {regional && (
                            <datalist id="bedrock-models">
                                {BEDROCK_MODELS.map((model) => (
                                    <option key={model.id} value={model.id}>
                                        {model.name}
                                    </option>
                                ))}
                            </datalist>
                        )}
                    </FormControl>
                </FormRow>
                {regional && <BedrockRows draft={draft} set={set} />}
                <UrlRow draft={draft} set={set} />
                <KeyRow draft={draft} saved={saved} set={set} />
                {markable(draft) && <InsideRow draft={draft} set={set} />}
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
                    loading={test.isPending}
                    onClick={() => test.mutate()}
                >
                    <IconPlayerPlay aria-hidden="true" />
                    Test
                </Button>
                <div className="flex flex-wrap items-center gap-2">
                    <Button type="button" variant="outline" onClick={onDone}>
                        <IconX aria-hidden="true" />
                        Cancel
                    </Button>
                    <Button type="submit" disabled={!draft.name.trim()} loading={save.isPending}>
                        <IconDeviceFloppy aria-hidden="true" />
                        {editing ? "Save" : "Add reference model"}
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
    onEdit?: () => void;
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
        <li className="group/row flex flex-col gap-2 px-4 py-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-1 basis-80 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2">
                        <ProviderMark provider={reference.provider} />
                        <span className="font-semibold">{reference.name}</span>
                        <Badge variant="neutral">{reference.provider_label}</Badge>
                        {reference.inside_network && (
                            <Badge variant="success">Inside your network</Badge>
                        )}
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
                {onEdit && (
                    <RowActions>
                        <RowAction
                            label={`Test ${reference.name}`}
                            icon={<IconPlayerPlay />}
                            loading={test.isPending}
                            onClick={() => test.mutate()}
                        />
                        <RowAction
                            label={`Edit ${reference.name}`}
                            icon={<IconPencil />}
                            onClick={onEdit}
                        />
                        <ConfirmDialog
                            trigger={
                                <RowAction
                                    label={`Delete ${reference.name}`}
                                    icon={<IconTrash />}
                                    destructive
                                />
                            }
                            title={`Delete ${reference.name}?`}
                            description="Its encrypted key is removed. Scores it already made stay beside the versions."
                            confirmLabel="Delete"
                            destructive
                            onConfirm={() => remove.mutateAsync().catch(() => undefined)}
                        />
                    </RowActions>
                )}
            </div>
            {test.data && <CheckLine ok={test.data.ok} message={test.data.message} />}
            <ErrorLine error={test.error ?? remove.error} />
        </li>
    );
}

function PolicyLine({ refusal }: { refusal: string | null }) {
    return (
        <p className="text-sm text-muted-foreground">
            {refusal
                ? `${refusal}.`
                : "On. Builders can send a model's held-out rows to these providers."}
        </p>
    );
}

function ReferencePolicy() {
    const { policies, byName } = usePolicyMap();
    return (
        <>
            <PoliciesError policies={policies} />
            {policies.data && (
                <PolicySection
                    icon={IconShieldCheck}
                    section={REFERENCE_MODELS.policy}
                    description="Whether held-out rows may go to OpenAI, Anthropic, Google, Amazon Bedrock or another API to compare."
                    docs={`${DOCS_URL}/guides/reference-models`}
                    byName={byName}
                />
            )}
        </>
    );
}

export function ReferenceModelsSettingsPage() {
    const admin = useCan().admin;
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
            caption={
                admin
                    ? "Provider models to score against, route apps to and label rows with. Off unless the policy below is on."
                    : "Provider models an admin added to score against, route apps to and label rows with."
            }
        >
            <ErrorLine error={references.error} onRetry={references.refetch} />
            <SettingsSections>
                {admin && <ReferencePolicy />}
                <SettingsSection
                    icon={IconScale}
                    anchor={REFERENCE_MODELS.models.anchor}
                    title={REFERENCE_MODELS.models.title}
                    description={
                        <div className="flex flex-col gap-2">
                            <span>
                                Addresses must pass the network policy. Keys are write-only.
                            </span>
                            {data && <PolicyLine refusal={data.refusal} />}
                        </div>
                    }
                    actions={
                        !admin ? undefined : data?.allowed ? (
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
                                className="mx-0 mt-0 flex h-64 max-w-none flex-col justify-center rounded-none border-0"
                            >
                                {admin
                                    ? "Add GPT, Claude, Gemini, Claude on Amazon Bedrock or a model behind any OpenAI-compatible URL with its key and list price. Builders then score it on a model's held-out rows from its Evaluation tab."
                                    : "An admin adds GPT, Claude, Gemini or another provider's model here. You then score it on a model's held-out rows from its Evaluation tab."}
                            </EmptyState>
                        ) : (
                            <ul className="flex flex-col divide-y">
                                {list.map((reference) => (
                                    <ReferenceRow
                                        key={reference.id}
                                        reference={reference}
                                        currency={currency}
                                        onEdit={admin ? () => setEditing(reference) : undefined}
                                    />
                                ))}
                            </ul>
                        )}
                    </div>
                </SettingsSection>
                {data && (
                    <UpstreamRoutesSection
                        editable={admin}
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
