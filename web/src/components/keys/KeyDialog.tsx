import { IconDeviceFloppy, IconKey } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    CheckboxField,
    ChipInput,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Input,
    Label,
    RadioGroup,
    RadioGroupItem,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { useEffect, useState } from "react";
import { type KeyCreated, type KeyInfo, type ModelRef, api, unwrap } from "~/api/client";
import { keys, useKeyExpiry, useKeys } from "~/api/queries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { AllModelsLabel, type Choice, ModelPicker, idOf, refOf, useChoices } from "./scope";

export type KeyEditing = { mode: "create"; models: ModelRef[] } | { mode: "edit"; key: KeyInfo };

type Scope = "models" | "all";
type Access = "none" | "viewer" | "builder";

const ACCESS_OPTIONS: { value: Access; label: string }[] = [
    { value: "none", label: "None" },
    { value: "viewer", label: "Viewer" },
    { value: "builder", label: "Builder" },
];
const ACCESS_HINT =
    "Lets agents such as Claude Code and Cursor use minibrain through MCP as you, with this role, or yours if lower, on this key's models and documents only. Adding models and reading datasets need All models. Every change they make is in the audit log under the key.";

const DOCUMENTS_HINT =
    "Access labels its calls may read in a model's index. Documents without labels are open to every key on the model.";

export function labelList(text: string): string[] {
    return [
        ...new Set(
            text
                .split(",")
                .map((label) => label.trim())
                .filter(Boolean),
        ),
    ];
}

const DEFAULT_EXPIRY = "default";
const PRESET_DAYS = [30, 90, 180, 365];

function daysText(days: number): string {
    return days === 365 ? "1 year" : `${days} days`;
}

function expiryOptions(maxDays: number | null): { value: string; label: string }[] {
    const presets = PRESET_DAYS.filter((days) => maxDays === null || days < maxDays).map(
        (days) => ({ value: String(days), label: daysText(days) }),
    );
    const fallback =
        maxDays === null ? "Install default" : `${daysText(maxDays)} · install maximum`;
    return [{ value: DEFAULT_EXPIRY, label: fallback }, ...presets];
}

function expiryHint(maxDays: number | null): string {
    return maxDays === null
        ? "Install default follows the API key expiry policy."
        : `Keys on this install expire within ${daysText(maxDays)}, set by the API key expiry policy.`;
}

export function useRefreshKeys() {
    const client = useQueryClient();
    return () =>
        Promise.all([
            client.invalidateQueries({ queryKey: keys.apiKeys }),
            client.invalidateQueries({ queryKey: keys.allModels }),
        ]);
}

function nameProblem(
    name: string,
    scope: Scope,
    picked: Set<string>,
    existing: KeyInfo[],
    choices: Choice[],
): string | null {
    const wanted = name.trim().toLowerCase();
    if (!wanted) {
        return "Name the key, so you can tell its calls apart in the logs.";
    }
    const named = existing.filter((key) => key.name.trim().toLowerCase() === wanted);
    const everything = named.find((key) => key.all_models);
    if (everything) {
        return `A key called ${everything.name} already calls every model.`;
    }
    if (scope === "all" && named.length > 0) {
        return `A key called ${named[0]?.name} already exists.`;
    }
    for (const key of named) {
        const model = key.models.find((item) => picked.has(idOf(item)));
        if (model) {
            const label = choices.find((choice) => idOf(choice) === idOf(model))?.name;
            return `A key called ${key.name} already calls ${label ?? model.name}.`;
        }
    }
    return null;
}

function ScopeChoice({ value, onChange }: { value: Scope; onChange: (scope: Scope) => void }) {
    return (
        <RadioGroup
            value={value}
            onValueChange={(next) => onChange(next === "all" ? "all" : "models")}
            className="flex flex-col gap-3"
            aria-label="Scope"
        >
            <Label className="flex items-start gap-2 font-normal">
                <RadioGroupItem value="models" className="mt-0.5" />
                <span className="flex flex-col">
                    <span>Specific models</span>
                    <span className="text-sm text-muted-foreground">
                        Only the models you pick below.
                    </span>
                </span>
            </Label>
            <Label className="flex items-start gap-2 font-normal">
                <RadioGroupItem value="all" className="mt-0.5" />
                <span className="flex flex-col">
                    <AllModelsLabel />
                    <span className="text-sm text-muted-foreground">
                        Every model on this install, including models added later. Admins only.
                    </span>
                </span>
            </Label>
        </RadioGroup>
    );
}

function AccessSelect({ value, onChange }: { value: Access; onChange: (value: Access) => void }) {
    return (
        <Select
            value={value}
            onValueChange={(next) =>
                onChange(ACCESS_OPTIONS.find((option) => option.value === next)?.value ?? "none")
            }
        >
            <SelectTrigger id="key-access" className="w-full">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {ACCESS_OPTIONS.map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                        {option.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function ExpirySelect({
    value,
    maxDays,
    onChange,
}: {
    value: string;
    maxDays: number | null;
    onChange: (value: string) => void;
}) {
    return (
        <Select value={value} onValueChange={(next) => onChange(String(next ?? DEFAULT_EXPIRY))}>
            <SelectTrigger id="key-expiry" className="w-full">
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {expiryOptions(maxDays).map((option) => (
                    <SelectItem key={option.value} value={option.value}>
                        {option.label}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export function KeyDialog({
    editing,
    onOpenChange,
    onCreated,
}: {
    editing: KeyEditing | null;
    onOpenChange: (open: boolean) => void;
    onCreated: (key: KeyCreated) => void;
}) {
    const can = useCan();
    const refresh = useRefreshKeys();
    const choices = useChoices();
    const existing = useKeys();
    const limit = useKeyExpiry(editing?.mode === "create");
    const maxDays = limit.data?.max_days ?? null;
    const [touched, setTouched] = useState(false);
    const [name, setName] = useState("");
    const [scope, setScope] = useState<Scope>("models");
    const [expiry, setExpiry] = useState(DEFAULT_EXPIRY);
    const [access, setAccess] = useState<Access>("none");
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const [labels, setLabels] = useState("");
    const [everyDocument, setEveryDocument] = useState(false);
    useEffect(() => {
        if (editing?.mode === "edit") {
            setName(editing.key.name);
            setScope(editing.key.all_models ? "all" : "models");
            setPicked(new Set(editing.key.models.map(idOf)));
            setLabels((editing.key.document_labels ?? []).join(", "));
            setEveryDocument(editing.key.all_documents ?? false);
        } else if (editing) {
            setName("");
            setTouched(false);
            setScope("models");
            setExpiry(DEFAULT_EXPIRY);
            setAccess("none");
            setPicked(new Set(editing.models.map(idOf)));
            setLabels("");
            setEveryDocument(false);
        }
    }, [editing]);
    const save = useMutation({
        mutationFn: async () => {
            const everything = scope === "all";
            const scoped = {
                all_models: everything,
                models: everything ? [] : [...picked].map(refOf),
            };
            const documents = { all_documents: everyDocument, document_labels: labelList(labels) };
            if (editing?.mode === "edit") {
                await unwrap(
                    api.PUT("/api/keys/{key_id}/models", {
                        params: { path: { key_id: editing.key.id } },
                        body: scoped,
                    }),
                );
                await unwrap(
                    api.PUT("/api/keys/{key_id}/documents", {
                        params: { path: { key_id: editing.key.id } },
                        body: documents,
                    }),
                );
                return;
            }
            const within = maxDays === null || Number(expiry) < maxDays;
            const days = expiry === DEFAULT_EXPIRY || !within ? null : Number(expiry);
            const role = can.admin && access !== "none" ? access : null;
            onCreated(
                await unwrap(
                    api.POST("/api/keys", {
                        body: {
                            name: name.trim(),
                            expires_in_days: days,
                            role,
                            ...scoped,
                            ...documents,
                        },
                    }),
                ),
            );
        },
        onSuccess: async () => {
            await refresh();
            onOpenChange(false);
        },
    });
    const toggle = (id: string, on: boolean) =>
        setPicked((current) => {
            const next = new Set(current);
            if (on) {
                next.add(id);
            } else {
                next.delete(id);
            }
            return next;
        });
    const creating = editing?.mode !== "edit";
    const others = (existing.data ?? []).filter(
        (key) => editing?.mode !== "edit" || key.id !== editing.key.id,
    );
    const problem = creating ? nameProblem(name, scope, picked, others, choices) : null;
    const empty = scope === "models" && picked.size === 0;
    const showScope = can.admin;
    return (
        <Dialog open={editing !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-xl">
                <form
                    onSubmit={(event) => {
                        event.preventDefault();
                        setTouched(true);
                        if (!problem && !empty) {
                            save.mutate();
                        }
                    }}
                    noValidate
                    className="contents"
                >
                    <DialogHeader>
                        <DialogTitle>
                            {creating ? "Create key" : `Edit ${editing?.key.name}`}
                        </DialogTitle>
                        <DialogDescription>
                            {creating
                                ? "The key calls only the models in its scope. The full key is shown once."
                                : "Apps using this key lose access to models you clear, within a second."}
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        {creating && (
                            <FormRow id="key-name" label="Name" align="start">
                                <FormControl
                                    width="full"
                                    hint="Shown in the key list, the request log and Callers."
                                    error={touched || name ? (problem ?? undefined) : undefined}
                                >
                                    <Input
                                        id="key-name"
                                        value={name}
                                        onChange={(event) => setName(event.target.value)}
                                        onBlur={() => setTouched(true)}
                                        placeholder="helpdesk-app"
                                        maxLength={60}
                                        required
                                        autoFocus
                                        aria-invalid={Boolean((touched || name) && problem)}
                                    />
                                </FormControl>
                            </FormRow>
                        )}
                        {showScope && (
                            <FormRow label="Scope" align="start">
                                <ScopeChoice value={scope} onChange={setScope} />
                            </FormRow>
                        )}
                        {scope === "models" && (
                            <FormRow label="Models" align="start">
                                <FormControl width="full">
                                    <ModelPicker
                                        choices={choices}
                                        picked={picked}
                                        onToggle={toggle}
                                    />
                                </FormControl>
                            </FormRow>
                        )}
                        <FormRow id="key-documents" label="Documents" align="start">
                            <FormControl width="full" hint={DOCUMENTS_HINT}>
                                <ChipInput
                                    id="key-documents"
                                    className="max-h-32"
                                    value={labelList(labels)}
                                    onValueChange={(next) => setLabels(next.join(", "))}
                                    placeholder="Type a label, then Enter"
                                    disabled={everyDocument}
                                />
                                {can.admin && (
                                    <CheckboxField
                                        id="key-every-document"
                                        label="Every document, whatever its labels"
                                        checked={everyDocument}
                                        onCheckedChange={(checked) =>
                                            setEveryDocument(checked === true)
                                        }
                                    />
                                )}
                            </FormControl>
                        </FormRow>
                        {creating && can.admin && (
                            <FormRow id="key-access" label="MCP access" align="start">
                                <FormControl width="full" hint={ACCESS_HINT}>
                                    <AccessSelect value={access} onChange={setAccess} />
                                </FormControl>
                            </FormRow>
                        )}
                        {creating && (
                            <FormRow id="key-expiry" label="Expires" align="start">
                                <FormControl width="full" hint={expiryHint(maxDays)}>
                                    <ExpirySelect
                                        value={
                                            maxDays !== null && Number(expiry) >= maxDays
                                                ? DEFAULT_EXPIRY
                                                : expiry
                                        }
                                        maxDays={maxDays}
                                        onChange={setExpiry}
                                    />
                                </FormControl>
                            </FormRow>
                        )}
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={empty || (touched && Boolean(problem))}
                            loading={save.isPending}
                        >
                            {creating ? (
                                <IconKey aria-hidden="true" />
                            ) : (
                                <IconDeviceFloppy aria-hidden="true" />
                            )}
                            {creating ? "Create key" : "Save"}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}
