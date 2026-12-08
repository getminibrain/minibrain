import {
    IconDeviceFloppy,
    IconPencil,
    IconPlus,
    IconRoute,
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
    RowAction,
    RowActions,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    Switch,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import { api, succeed, unwrap } from "~/api/client";
import { type ReferenceModelInfo, referenceKeys } from "~/api/referenceQueries";
import {
    type UpstreamRouteInfo,
    type UpstreamRoutes,
    upstreamKeys,
    useUpstreamRoutes,
} from "~/api/upstreamQueries";
import { BlockedButton } from "~/components/BlockedButton";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine } from "~/components/Section";
import { SettingsSection } from "~/components/SettingsSection";
import { StatusText } from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { ProviderMark } from "~/pages/models/detail/evaluation/references";
import { REFERENCE_MODELS } from "~/pages/settings/settingsIndex";

type Draft = { name: string; reference: number | null; kept: boolean };

function useRefresh() {
    const client = useQueryClient();
    return () =>
        Promise.all([
            client.invalidateQueries({ queryKey: upstreamKeys.routes }),
            client.invalidateQueries({ queryKey: referenceKeys.models }),
            client.invalidateQueries({ queryKey: ["system", "install"] }),
        ]);
}

function keptText(route: UpstreamRouteInfo): string {
    return route.request_bodies ? "Keeps inputs and answers" : "Logs without content";
}

function RouteForm({
    editing,
    references,
    routes,
    onDone,
}: {
    editing: UpstreamRouteInfo | null;
    references: ReferenceModelInfo[];
    routes: UpstreamRoutes;
    onDone: () => void;
}) {
    const refresh = useRefresh();
    const locked = routes.request_bodies_locked;
    const [draft, setDraft] = useState<Draft>(() => ({
        name: editing?.name ?? "",
        reference: editing?.reference_model_id ?? references[0]?.id ?? null,
        kept: editing ? editing.request_bodies_chosen : true,
    }));
    const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));
    const save = useMutation({
        mutationFn: () => {
            const body = {
                name: draft.name.trim(),
                reference_model_id: draft.reference ?? 0,
                request_bodies: draft.kept,
            };
            return editing
                ? unwrap(
                      api.PUT("/api/upstream-routes/{route_id}", {
                          params: { path: { route_id: editing.id } },
                          body,
                      }),
                  )
                : unwrap(api.POST("/api/upstream-routes", { body }));
        },
        onSuccess: async () => {
            await refresh();
            onDone();
        },
    });
    const submit = (event: FormEvent) => {
        event.preventDefault();
        save.mutate();
    };
    const shown = locked ? routes.request_bodies_default : draft.kept;
    return (
        <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
            <FormRows>
                <FormRow
                    id="route-name"
                    label="Name"
                    detail="The model name apps send."
                    tip="Lowercase letters, numbers, dots and dashes. Models and routes share API names."
                >
                    <FormControl width="text">
                        <Input
                            id="route-name"
                            className="font-mono"
                            spellCheck={false}
                            value={draft.name}
                            placeholder="support-gpt"
                            onChange={(event) => set({ name: event.target.value })}
                        />
                    </FormControl>
                </FormRow>
                <FormRow id="route-reference" label="Reference model" detail="Answers every call.">
                    <FormControl width="text">
                        <Select
                            value={draft.reference === null ? undefined : String(draft.reference)}
                            onValueChange={(value) =>
                                set({ reference: value ? Number(value) : null })
                            }
                        >
                            <SelectTrigger id="route-reference" className="w-full">
                                <SelectValue placeholder="Pick a reference model" />
                            </SelectTrigger>
                            <SelectContent>
                                {references.map((reference) => (
                                    <SelectItem key={reference.id} value={String(reference.id)}>
                                        <span className="flex items-center gap-2">
                                            <ProviderMark provider={reference.provider} />
                                            {reference.name}
                                        </span>
                                    </SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                    </FormControl>
                </FormRow>
                <FormRow
                    id="route-kept"
                    label="Keep request inputs and answers"
                    detail={
                        locked
                            ? "Locked for every model and route under Settings, Security."
                            : "Needed to turn the calls into training data."
                    }
                    tip="Keeps each call's last user message and answer with its log, for as long as Log retention keeps request logs."
                >
                    <Switch
                        id="route-kept"
                        checked={shown}
                        disabled={locked}
                        onCheckedChange={(kept) => set({ kept })}
                    />
                </FormRow>
            </FormRows>
            <ErrorLine error={save.error} />
            <DialogFooter>
                <Button type="button" variant="outline" onClick={onDone}>
                    <IconX aria-hidden="true" />
                    Cancel
                </Button>
                <Button
                    type="submit"
                    disabled={!draft.name.trim() || draft.reference === null}
                    loading={save.isPending}
                >
                    <IconDeviceFloppy aria-hidden="true" />
                    {editing ? "Save" : "Add route"}
                </Button>
            </DialogFooter>
        </form>
    );
}

function RouteRow({ route, onEdit }: { route: UpstreamRouteInfo; onEdit: () => void }) {
    const refresh = useRefresh();
    const remove = useMutation({
        mutationFn: () =>
            succeed(
                api.DELETE("/api/upstream-routes/{route_id}", {
                    params: { path: { route_id: route.id } },
                }),
            ),
        onSuccess: refresh,
    });
    const target = route.reference
        ? `${route.reference} (${route.provider_label})`
        : "No reference model";
    const keys = route.keys === 1 ? "1 key names it" : `${count(route.keys)} keys name it`;
    const calls = route.calls === 1 ? "1 call" : `${count(route.calls)} calls`;
    return (
        <li className="group/row flex flex-col gap-2 px-4 py-3">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-1 basis-80 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2">
                        {route.provider ? (
                            <ProviderMark provider={route.provider} />
                        ) : (
                            <IconRoute
                                aria-hidden="true"
                                className="size-4 text-muted-foreground"
                            />
                        )}
                        <span className="font-mono font-semibold">{route.name}</span>
                        <span className="text-muted-foreground">to</span>
                        <span>{target}</span>
                        <Badge variant={route.request_bodies ? "info" : "neutral"}>
                            {keptText(route)}
                        </Badge>
                        {route.inside_network && (
                            <Badge variant="success">Inside your network</Badge>
                        )}
                    </span>
                    {route.base_url && (
                        <span className="font-mono text-sm break-all text-muted-foreground">
                            {`${route.provider_model} at ${route.base_url}`}
                        </span>
                    )}
                    <span className="text-sm text-muted-foreground tabular-nums">
                        {`${calls} · ${keys}`}
                    </span>
                    {route.problem && (
                        <StatusText tone="destructive" className="whitespace-normal">
                            {route.problem}
                        </StatusText>
                    )}
                </div>
                <RowActions>
                    <RowAction
                        label={`Edit ${route.name}`}
                        icon={<IconPencil />}
                        onClick={onEdit}
                    />
                    <ConfirmDialog
                        trigger={
                            <RowAction
                                label={`Delete ${route.name}`}
                                icon={<IconTrash />}
                                destructive
                            />
                        }
                        title={`Delete ${route.name}?`}
                        description="Apps calling this name get 404 from then on, and keys stop naming it. Its request logs stay."
                        confirmLabel="Delete"
                        destructive
                        onConfirm={() => remove.mutateAsync().catch(() => undefined)}
                    />
                </RowActions>
            </div>
            <ErrorLine error={remove.error} />
        </li>
    );
}

export function UpstreamRoutesSection({
    references,
    allowed,
    refusal,
}: {
    references: ReferenceModelInfo[];
    allowed: boolean;
    refusal: string | null;
}) {
    const routes = useUpstreamRoutes();
    const [editing, setEditing] = useState<UpstreamRouteInfo | "new" | null>(null);
    const data = routes.data;
    const list = data?.routes ?? [];
    const reason = !allowed
        ? (refusal ?? "Reference models are off")
        : references.length === 0
          ? "Add a reference model first"
          : null;
    const add = (
        <>
            <IconPlus aria-hidden="true" />
            {REFERENCE_MODELS.routes.settings.add.label}
        </>
    );
    return (
        <SettingsSection
            icon={IconRoute}
            anchor={REFERENCE_MODELS.routes.anchor}
            title={REFERENCE_MODELS.routes.title}
            description="Apps send their OpenAI-style chat calls to a route's name; minibrain forwards them to the reference model, returns its answer unchanged and logs the call. Those calls go to that provider."
            actions={
                reason === null ? (
                    <Button onClick={() => setEditing("new")}>{add}</Button>
                ) : (
                    <BlockedButton reason={reason}>{add}</BlockedButton>
                )
            }
            flush
        >
            <ErrorLine error={routes.error} onRetry={routes.refetch} />
            <div className="min-h-48">
                {data && list.length === 0 ? (
                    <EmptyState
                        variant="panel"
                        title="No upstream routes yet"
                        className="mx-0 mt-0 flex h-48 max-w-none flex-col justify-center rounded-none border-0"
                    >
                        Point an app that calls GPT, Claude or Gemini at a route, and its calls
                        become data to train your own model on. Switch the app later by changing the
                        model name.
                    </EmptyState>
                ) : (
                    <ul className="flex flex-col divide-y">
                        {list.map((route) => (
                            <RouteRow
                                key={route.id}
                                route={route}
                                onEdit={() => setEditing(route)}
                            />
                        ))}
                    </ul>
                )}
            </div>
            <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
                <DialogContent className="sm:max-w-2xl">
                    <DialogHeader>
                        <DialogTitle>
                            {editing === null || editing === "new"
                                ? "New upstream route"
                                : `Edit ${editing.name}`}
                        </DialogTitle>
                        <DialogDescription>
                            Every call to this name goes to the reference model's provider, under
                            the provider's terms. Calls are logged; keys reach the route as they
                            reach a model.
                        </DialogDescription>
                    </DialogHeader>
                    {editing !== null && data && (
                        <RouteForm
                            key={editing === "new" ? "new" : editing.id}
                            editing={editing === "new" ? null : editing}
                            references={references}
                            routes={data}
                            onDone={() => setEditing(null)}
                        />
                    )}
                </DialogContent>
            </Dialog>
        </SettingsSection>
    );
}
