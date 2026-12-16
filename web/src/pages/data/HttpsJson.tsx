import { IconDeviceFloppy, IconPlus, IconX } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Input,
    Link,
} from "obp-ui";
import { type ReactNode, useEffect, useState } from "react";
import {
    type DatasetSummary,
    type SourceAdded,
    type SourceSummary,
    api,
    unwrap,
} from "~/api/client";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, Stat } from "~/components/Section";
import { StatusText } from "~/components/models/StatusText";
import { count } from "~/lib/format";
import { useResetWhenOpened } from "~/lib/resetWhenOpened";
import { SETTINGS_PATHS } from "~/lib/settingsPaths";
import { bytes } from "~/lib/time";
import { usesSource } from "./catalogue";
import { useDataRefresh, useSourceNameProblem } from "./parts";

const NETWORK_PATH = SETTINGS_PATHS.network;

const SECRET_TIP = "Encrypted on this server and never shown again, like a connection's secret.";

const JSON_PATH_TIP =
    'The keys to the list of rows, joined by dots: data.items for a response such as {"data": {"items": [...]}}. A number picks a list item. Leave it empty when the whole response is the list.';

const WHOLE_RESPONSE =
    "No paging and no incremental sync: each read fetches the whole response with one GET, up to 64 MB and the row limit, within 30 seconds.";

type Draft = {
    url: string;
    jsonPath: string;
    headerName: string;
    headerValue: string;
    name: string;
    replacing: boolean;
};

const EMPTY: Draft = {
    url: "",
    jsonPath: "",
    headerName: "",
    headerValue: "",
    name: "",
    replacing: false,
};

function draftOf(source: SourceSummary | null): Draft {
    if (!source) {
        return EMPTY;
    }
    return {
        url: source.path ?? "",
        jsonPath: source.json_path ?? "",
        headerName: source.header_name ?? "",
        headerValue: "",
        name: source.name,
        replacing: !source.header_set,
    };
}

function urlProblem(url: string): string | null {
    const value = url.trim();
    if (!value || value.startsWith("https://")) {
        return null;
    }
    return "The URL must start with https://.";
}

function HeaderValueRow({
    draft,
    saved,
    onChange,
}: {
    draft: Draft;
    saved: boolean;
    onChange: (patch: Partial<Draft>) => void;
}) {
    if (saved && !draft.replacing) {
        return (
            <FormRow label="Header value" detail="Encrypted" tip={SECRET_TIP}>
                <span className="flex items-center gap-3">
                    <Button
                        type="button"
                        variant="outline"
                        onClick={() => onChange({ replacing: true })}
                    >
                        Replace
                    </Button>
                    <StatusText tone="success">Set</StatusText>
                </span>
            </FormRow>
        );
    }
    return (
        <FormRow
            id="https-header-value"
            label="Header value"
            detail={saved ? "Replaces the saved one" : "Encrypted"}
            tip={SECRET_TIP}
        >
            <FormControl width="full">
                <Input
                    id="https-header-value"
                    type="password"
                    autoComplete="off"
                    value={draft.headerValue}
                    placeholder="Bearer …"
                    disabled={!draft.headerName.trim()}
                    onChange={(event) => onChange({ headerValue: event.target.value })}
                />
            </FormControl>
        </FormRow>
    );
}

export function HttpsDialog({
    open,
    source = null,
    onOpenChange,
    onAdded,
}: {
    open: boolean;
    source?: SourceSummary | null;
    onOpenChange: (open: boolean) => void;
    onAdded?: (source: SourceAdded) => void;
}) {
    const refresh = useDataRefresh();
    const [draft, setDraft] = useState<Draft>(() => draftOf(source));
    const editing = source !== null;
    const nameProblem = useSourceNameProblem(editing ? "" : draft.name);
    const set = (patch: Partial<Draft>) => setDraft((current) => ({ ...current, ...patch }));
    useEffect(() => {
        if (open) {
            setDraft(draftOf(source));
        }
    }, [open, source]);
    const headerName = draft.headerName.trim();
    const saved = Boolean(source?.header_set) && headerName !== "";
    const save = useMutation({
        mutationFn: async () => {
            const header = {
                json_path: draft.jsonPath.trim() || null,
                header_name: headerName || null,
                header_value: headerName ? draft.headerValue || null : null,
            };
            if (source) {
                return unwrap(
                    api.PUT("/api/sources/{source_id}/https", {
                        params: { path: { source_id: source.id } },
                        body: { url: draft.url.trim(), ...header },
                    }),
                );
            }
            return unwrap(
                api.POST("/api/sources/https", {
                    body: { url: draft.url.trim(), ...header, name: draft.name.trim() || null },
                }),
            );
        },
        onSuccess: async (result) => {
            await refresh();
            onOpenChange(false);
            if (!editing && onAdded) {
                onAdded(result as SourceAdded);
            }
        },
    });
    useResetWhenOpened(open, save);
    const problem = urlProblem(draft.url);
    const needsValue = headerName !== "" && !saved && !draft.headerValue;
    const ready = draft.url.trim() !== "" && !problem && !nameProblem && !needsValue;
    return (
        <Dialog open={open} onOpenChange={(next) => !next && onOpenChange(false)}>
            <DialogContent className="sm:max-w-2xl">
                <form
                    className="flex flex-col gap-6"
                    noValidate
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (ready && !save.isPending) {
                            save.mutate();
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>
                            {editing ? `Change ${source.name}` : "Add an HTTPS JSON source"}
                        </DialogTitle>
                        <DialogDescription>
                            Rows from a URL that answers with JSON: a list, or a list inside the
                            response. {WHOLE_RESPONSE} Its host must be allowed by the{" "}
                            <Link href={NETWORK_PATH} className="text-primary hover:underline">
                                Network policy
                            </Link>
                            .
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="narrow">
                        <FormRow
                            id="https-url"
                            label="URL"
                            detail="HTTPS only"
                            align={problem ? "start" : undefined}
                            tip="With its query string. Plain http:// and a user name or password in the URL are refused, and redirects are not followed."
                        >
                            <FormControl width="full" error={problem ?? undefined}>
                                <Input
                                    id="https-url"
                                    value={draft.url}
                                    className="font-mono"
                                    placeholder="https://api.example.com/v1/tickets?status=closed"
                                    aria-invalid={problem ? true : undefined}
                                    onChange={(event) => set({ url: event.target.value })}
                                />
                            </FormControl>
                        </FormRow>
                        <FormRow
                            id="https-json-path"
                            label="JSON path"
                            detail="Optional"
                            tip={JSON_PATH_TIP}
                        >
                            <FormControl width="full">
                                <Input
                                    id="https-json-path"
                                    value={draft.jsonPath}
                                    className="font-mono"
                                    placeholder="data.items"
                                    onChange={(event) => set({ jsonPath: event.target.value })}
                                />
                            </FormControl>
                        </FormRow>
                        <FormRow
                            id="https-header-name"
                            label="Header"
                            detail="Optional"
                            tip="A header sent with each request, for an API key or a token, such as Authorization."
                        >
                            <FormControl width="full">
                                <Input
                                    id="https-header-name"
                                    value={draft.headerName}
                                    className="font-mono"
                                    placeholder="Authorization"
                                    onChange={(event) => set({ headerName: event.target.value })}
                                />
                            </FormControl>
                        </FormRow>
                        <HeaderValueRow draft={draft} saved={saved} onChange={set} />
                        {!editing && (
                            <FormRow
                                id="https-name"
                                label="Name"
                                detail="Optional"
                                align={nameProblem ? "start" : undefined}
                                tip="Taken from the URL if empty; a taken name gets a number."
                            >
                                <FormControl width="full" error={nameProblem ?? undefined}>
                                    <Input
                                        id="https-name"
                                        value={draft.name}
                                        maxLength={120}
                                        aria-invalid={nameProblem ? true : undefined}
                                        onChange={(event) => set({ name: event.target.value })}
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
                        <Button type="submit" disabled={!ready} loading={save.isPending}>
                            {editing ? (
                                <IconDeviceFloppy aria-hidden="true" />
                            ) : (
                                <IconPlus aria-hidden="true" />
                            )}
                            {editing ? "Save" : "Add source"}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function HttpsGroup({
    sources,
    datasets,
    action,
}: {
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    action?: ReactNode;
}) {
    const members = sources.filter((source) => source.kind === "https");
    const built = datasets.filter((dataset) =>
        members.some((source) => usesSource(dataset, source.id)),
    );
    return (
        <div className="flex flex-col gap-6">
            <header className="flex items-start justify-between gap-6">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h2 className="text-2xl font-semibold">HTTPS JSON</h2>
                    <p className="text-muted-foreground">
                        Rows from a URL that answers with JSON, read as one table each time a query
                        runs. Changes are tracked by a SHA-256 of the response. Each dataset version
                        copies the rows.
                    </p>
                </div>
                {action}
            </header>
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Sources" value={count(members.length)} />
                <Stat label="Datasets" value={count(built.length)} />
                {members.length > 0 && (
                    <Stat
                        label="Size"
                        value={bytes(members.reduce((sum, source) => sum + source.size, 0))}
                    />
                )}
            </div>
            <p className="text-muted-foreground">{WHOLE_RESPONSE}</p>
            <p className="text-muted-foreground">
                {members.length === 0
                    ? "No URLs yet. Pick HTTPS JSON under Add; each one becomes a table in dataset SQL."
                    : "Pick a source to see its columns, rows and how its changes are tracked."}
            </p>
        </div>
    );
}

export function HttpsFacts({ source }: { source: SourceSummary }) {
    if (source.kind !== "https") {
        return null;
    }
    return (
        <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-x-3 gap-y-1.5">
            <dt className="text-muted-foreground">URL</dt>
            <dd className="font-mono break-all">{source.path}</dd>
            <dt className="text-muted-foreground">JSON path</dt>
            <dd className={source.json_path ? "font-mono" : undefined}>
                {source.json_path ?? "None: the response is the list"}
            </dd>
            <dt className="text-muted-foreground">Header</dt>
            <dd>
                {source.header_name ? (
                    <>
                        <span className="font-mono">{source.header_name}</span>
                        <span className="text-muted-foreground">
                            {source.header_set ? " · value set, encrypted" : " · no value saved"}
                        </span>
                    </>
                ) : (
                    "None"
                )}
            </dd>
            <dt className="text-muted-foreground">Reads</dt>
            <dd>{WHOLE_RESPONSE}</dd>
            <dt className="text-muted-foreground">Changes</dt>
            <dd>{source.fingerprint_detail ?? "Not read yet"}</dd>
            {source.fingerprint && (
                <>
                    <dt className="text-muted-foreground">Fingerprint</dt>
                    <dd className="font-mono break-all text-muted-foreground">
                        {source.fingerprint.slice(0, 16)}
                    </dd>
                </>
            )}
        </dl>
    );
}
