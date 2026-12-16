import { IconDeviceFloppy, IconKey, IconX } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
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
import { type ReactNode, useEffect, useState } from "react";
import { type KeyCreated, type KeyInfo, type ModelRef, api, unwrap } from "~/api/client";
import { keys, useKeyExpiry, useKeys } from "~/api/queries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { useCan } from "~/lib/access";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";
import { AllModelsLabel, type Choice, ModelPicker, idOf, refOf, useChoices } from "./scope";

export type KeyEditing = { mode: "create"; models: ModelRef[] } | { mode: "edit"; key: KeyInfo };

type Scope = "all" | "models";
type Reads = "open" | "groups" | "all";
type Access = "none" | "viewer" | "builder";

const ACCESS_OPTIONS: { value: Access; label: string }[] = [
    { value: "none", label: "None" },
    { value: "viewer", label: "Viewer" },
    { value: "builder", label: "Builder" },
];

const TIPS = {
    name: "Shown in the key list, the request log and Callers.",
    models: "The models and upstream routes the key calls. All models includes models added later.",
    documents:
        "For models that answer from documents. A document with no access group is open to every key; one in access groups only to keys in one of them.",
    agents: "Lets agents such as Claude Code use minibrain through MCP, as you, with this role or yours if lower. Every change is audited under the key.",
} as const;

const DEFAULT_EXPIRY = "default";
const PRESET_DAYS = [30, 90, 180, 365];
const BUILDER_WIDE_DAYS = 90;

function daysText(days: number): string {
    return days === 365 ? "1 year" : `${days} days`;
}

function expiryOptions(maxDays: number | null): { value: string; label: string }[] {
    const presets = PRESET_DAYS.filter((days) => maxDays === null || days < maxDays).map(
        (days) => ({ value: String(days), label: daysText(days) }),
    );
    const fallback =
        maxDays === null ? "Install default" : `${daysText(maxDays)} · the most allowed`;
    return [{ value: DEFAULT_EXPIRY, label: fallback }, ...presets];
}

function expiryTip(maxDays: number | null, capped: boolean): string {
    if (capped) {
        return `A Builder's key for all models or for agents expires within ${daysText(BUILDER_WIDE_DAYS)}; an Admin's can last longer.`;
    }
    return maxDays === null
        ? "Install default follows the API key expiry policy."
        : `Keys on this install expire within ${daysText(maxDays)}, set by the API key expiry policy.`;
}

function cappedDays(maxDays: number | null, capped: boolean): number | null {
    if (!capped) {
        return maxDays;
    }
    return maxDays === null ? BUILDER_WIDE_DAYS : Math.min(maxDays, BUILDER_WIDE_DAYS);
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
        return "Name the key.";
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

function RadioRow({ value, children }: { value: string; children: ReactNode }) {
    return (
        <Label className="flex h-6 items-center gap-2 font-normal">
            <RadioGroupItem value={value} />
            {children}
        </Label>
    );
}

function ScopeChoice({ value, onChange }: { value: Scope; onChange: (scope: Scope) => void }) {
    return (
        <RadioGroup
            value={value}
            onValueChange={(next) => onChange(next === "all" ? "all" : "models")}
            className="flex flex-col gap-2"
            aria-label="Models"
        >
            <RadioRow value="all">
                <AllModelsLabel />
            </RadioRow>
            <RadioRow value="models">Selected models</RadioRow>
        </RadioGroup>
    );
}

function readsHint(reads: Reads, groups: string[]): string {
    if (reads === "all") {
        return "Every document, whatever its access groups.";
    }
    if (reads === "open" || groups.length === 0) {
        return "Documents with no access group.";
    }
    return `Documents with no access group, and those in ${groups.join(", ")}.`;
}

function DocumentsChoice({
    reads,
    groups,
    admin,
    onReads,
    onGroups,
}: {
    reads: Reads;
    groups: string[];
    admin: boolean;
    onReads: (reads: Reads) => void;
    onGroups: (groups: string[]) => void;
}) {
    return (
        <FormControl width="full" hint={readsHint(reads, groups)}>
            <RadioGroup
                value={reads}
                onValueChange={(next) =>
                    onReads(next === "all" ? "all" : next === "groups" ? "groups" : "open")
                }
                className="flex flex-col gap-2"
                aria-label="Documents"
            >
                {admin && <RadioRow value="all">All documents</RadioRow>}
                <RadioRow value="open">Open documents</RadioRow>
                <RadioRow value="groups">Access groups</RadioRow>
            </RadioGroup>
            {reads === "groups" && (
                <ChipInput
                    id="key-groups"
                    aria-label="Access groups"
                    className="ml-6 max-h-32"
                    value={groups}
                    onValueChange={onGroups}
                    placeholder={admin ? "Type a group, then Enter" : "A group you are in"}
                />
            )}
        </FormControl>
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

function readsOf(key: KeyInfo): Reads {
    if (key.all_documents) {
        return "all";
    }
    return (key.access_groups ?? []).length > 0 ? "groups" : "open";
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
    const [reads, setReads] = useState<Reads>("open");
    const [groups, setGroups] = useState<string[]>([]);
    useEffect(() => {
        if (editing?.mode === "edit") {
            setName(editing.key.name);
            setScope(editing.key.all_models ? "all" : "models");
            setPicked(new Set(editing.key.models.map(idOf)));
            setReads(readsOf(editing.key));
            setGroups(editing.key.access_groups ?? []);
        } else if (editing) {
            setName("");
            setTouched(false);
            setScope(editing.models.length === 0 ? "all" : "models");
            setExpiry(DEFAULT_EXPIRY);
            setAccess("none");
            setPicked(new Set(editing.models.map(idOf)));
            setReads("open");
            setGroups([]);
        }
    }, [editing]);
    const save = useMutation({
        mutationFn: async () => {
            const everything = scope === "all";
            const scoped = {
                all_models: everything,
                models: everything ? [] : [...picked].map(refOf),
            };
            const documents = {
                all_documents: reads === "all",
                access_groups: reads === "groups" ? groups : [],
            };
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
            const within = dayLimit === null || Number(expiry) < dayLimit;
            const chosen = expiry === DEFAULT_EXPIRY || !within ? null : Number(expiry);
            const days = chosen ?? (capped ? dayLimit : null);
            const role = access !== "none" ? access : null;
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
    useResetWhenOpened(editing, save);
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
    const capped = !can.admin && (scope === "all" || access !== "none");
    const dayLimit = cappedDays(maxDays, capped);
    const allModelsHint =
        creating && access === "builder" && scope !== "all"
            ? "Agents add models only with All models."
            : undefined;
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
                                ? "Shown once, then only its first characters."
                                : "Apps get the change within a second."}
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        {creating && (
                            <FormRow id="key-name" label="Name" tip={TIPS.name}>
                                <FormControl
                                    width="full"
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
                        <FormRow label="Models" tip={TIPS.models} align="start">
                            <FormControl width="full">
                                <ScopeChoice value={scope} onChange={setScope} />
                                {scope === "models" && (
                                    <ModelPicker
                                        choices={choices}
                                        picked={picked}
                                        onToggle={toggle}
                                    />
                                )}
                            </FormControl>
                        </FormRow>
                        <FormRow label="Documents" tip={TIPS.documents} align="start">
                            <DocumentsChoice
                                reads={reads}
                                groups={groups}
                                admin={can.admin}
                                onReads={setReads}
                                onGroups={setGroups}
                            />
                        </FormRow>
                        {creating && (
                            <FormRow id="key-access" label="Agents (MCP)" tip={TIPS.agents}>
                                <FormControl width="full" hint={allModelsHint}>
                                    <AccessSelect value={access} onChange={setAccess} />
                                </FormControl>
                            </FormRow>
                        )}
                        {creating && (
                            <FormRow
                                id="key-expiry"
                                label="Expires"
                                tip={expiryTip(maxDays, capped)}
                            >
                                <FormControl width="full">
                                    <ExpirySelect
                                        value={
                                            dayLimit !== null && Number(expiry) >= dayLimit
                                                ? DEFAULT_EXPIRY
                                                : expiry
                                        }
                                        maxDays={dayLimit}
                                        onChange={setExpiry}
                                    />
                                </FormControl>
                            </FormRow>
                        )}
                    </FormRows>
                    <ErrorLine error={save.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
                            <IconX aria-hidden="true" />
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
