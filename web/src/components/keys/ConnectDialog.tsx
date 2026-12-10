import {
    IconAlertTriangle,
    IconBook,
    IconCheck,
    IconCircleCheck,
    IconCircleX,
    IconKey,
    IconSend,
} from "@tabler/icons-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
    Button,
    CodeBlock,
    Collapsible,
    CollapsibleContent,
    CollapsibleTrigger,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Link,
    StatusDot,
    Tabs,
    TabsContent,
    TabsList,
    TabsTrigger,
    cn,
} from "obp-ui";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type KeyCreated, type ModelRow, api, unwrap } from "~/api/client";
import { useKeys, useModel } from "~/api/queries";
import { BlockedButton } from "~/components/BlockedButton";
import { CopyButton } from "~/components/CopyButton";
import { HarnessConfigs, SAMPLE } from "~/components/HarnessConfigs";
import { errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { API_REFERENCE_PATH, modelPageHref } from "~/lib/modelLinks";
import { isDeployed } from "~/pages/models/detail/header";
import { useRefreshKeys } from "./KeyDialog";
import { McpConfigs } from "./McpConfigs";
import { useChoices } from "./scope";

const KEY_PLACEHOLDER = "YOUR_KEY";
const MODEL_PLACEHOLDER = "MODEL_NAME";
const POLL_MS = 3000;

type Tab = "api" | "agent";

function feedbackCurl(baseUrl: string, model: string, key: string, kept: boolean): string {
    const body = {
        model,
        response_id: "chatcmpl-abc123",
        rating: "down",
        correction: "billing",
        ...(kept ? {} : { input: "I was charged twice" }),
    };
    return [
        `curl ${baseUrl}/feedback \\`,
        `  -H "Authorization: Bearer ${key}" \\`,
        `  -H "Content-Type: application/json" \\`,
        `  -d '${JSON.stringify(body, null, 4).replaceAll("\n", "\n  ")}'`,
    ].join("\n");
}

type TestResult = { ok: true; answer: string; ms: number } | { ok: false; message: string };

function keyName(model: string): string {
    const stamp = new Date().toISOString().slice(0, 19).replace("T", " ");
    return `${model} · ${stamp}`;
}

function failureText(status: number, model: string, detail: string): string {
    if (status === 401) {
        return "The key was not accepted. It may be revoked or expired.";
    }
    if (status === 403) {
        return `This key does not cover ${model}.`;
    }
    return detail || `The call failed with status ${status}.`;
}

async function sendTest(baseUrl: string, model: string, secret: string): Promise<TestResult> {
    const started = performance.now();
    const response = await fetch(`${baseUrl}/chat/completions`, {
        method: "POST",
        headers: { Authorization: `Bearer ${secret}`, "Content-Type": "application/json" },
        body: JSON.stringify({
            model,
            messages: [{ role: "user", content: SAMPLE }],
            max_tokens: 64,
        }),
    });
    const ms = Math.round(performance.now() - started);
    const data = await response.json().catch(() => null);
    if (!response.ok) {
        const detail = data?.error?.message ?? data?.detail ?? "";
        return { ok: false, message: failureText(response.status, model, String(detail)) };
    }
    const answer = String(data?.choices?.[0]?.message?.content ?? "").trim();
    return { ok: true, answer, ms };
}

function useNewestRequest(model: string, open: boolean) {
    return useQuery({
        queryKey: ["requests", "newest", model],
        queryFn: () =>
            unwrap(api.GET("/api/requests", { params: { query: { model: [model], limit: 1 } } })),
        enabled: open,
        refetchInterval: open ? POLL_MS : false,
    });
}

function Endpoint({ baseUrl, model }: { baseUrl: string; model: string }) {
    const cells = [
        { label: "Base URL", value: baseUrl },
        { label: "Model", value: model },
    ];
    return (
        <dl className="grid min-w-0 grid-cols-[3fr_2fr] divide-x rounded-md border">
            {cells.map((cell) => (
                <div key={cell.label} className="flex h-9 min-w-0 items-center gap-3 pr-0.5 pl-3">
                    <dt className="shrink-0 text-sm text-muted-foreground">{cell.label}</dt>
                    <dd className="min-w-0 flex-1 truncate font-mono text-sm">{cell.value}</dd>
                    <CopyButton value={cell.value} label={`Copy ${cell.label.toLowerCase()}`} />
                </div>
            ))}
        </dl>
    );
}

function covers(
    row: ModelRow,
    key: { all_models: boolean; models: { kind: string; key: string }[] },
) {
    return key.all_models || key.models.some((m) => m.kind === row.kind && m.key === row.key);
}

function ExistingKeys({
    row,
    href,
    onLeave,
}: { row: ModelRow; href: string; onLeave: () => void }) {
    const list = useKeys();
    const count = (list.data ?? []).filter(
        (key) => key.status === "active" && covers(row, key),
    ).length;
    return (
        <span className="text-muted-foreground">
            {"or use one from "}
            <Link href={href} onClick={onLeave} className="text-primary hover:underline">
                API keys
            </Link>
            {count > 0 && (
                <span className="tabular-nums">{` · ${count} ${count === 1 ? "covers" : "cover"} this model`}</span>
            )}
        </span>
    );
}

function NewKey({ secret }: { secret: string }) {
    return (
        <div className="flex min-w-0 flex-col gap-1.5">
            <div className="flex h-9 min-w-0 items-center gap-3 rounded-md border bg-muted pr-0.5 pl-3">
                <IconKey aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
                <span className="min-w-0 flex-1 truncate font-mono text-sm">{secret}</span>
                <CopyButton value={secret} label="Copy the API key" />
            </div>
            <span className="flex items-center gap-1.5 text-sm text-warning">
                <IconAlertTriangle aria-hidden="true" className="size-3.5" />
                Shown once: copy it now
            </span>
        </div>
    );
}

function KeyArea({
    row,
    secret,
    onCreated,
    onLeave,
}: {
    row: ModelRow | null;
    secret: string | null;
    onCreated: (key: KeyCreated) => void;
    onLeave: () => void;
}) {
    const can = useCan();
    const refreshKeys = useRefreshKeys();
    const create = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/keys", {
                    body: {
                        name: keyName(row?.key ?? "key"),
                        all_models: false,
                        models: row ? [{ kind: row.kind, key: row.key }] : [],
                    },
                }),
            ),
        onSuccess: async (created) => {
            onCreated(created);
            await refreshKeys();
        },
    });
    if (secret) {
        return <NewKey secret={secret} />;
    }
    if (!row) {
        return null;
    }
    if (!can.build) {
        return (
            <p className="text-muted-foreground">
                Ask a Builder for a key that covers this model, and use it in place of{" "}
                <span className="font-mono text-foreground">{KEY_PLACEHOLDER}</span>.
            </p>
        );
    }
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <Button type="button" loading={create.isPending} onClick={() => create.mutate()}>
                    <IconKey aria-hidden="true" />
                    Create a key
                </Button>
                <ExistingKeys row={row} href={modelPageHref(row.key, "api")} onLeave={onLeave} />
            </div>
            {create.error && (
                <span className="text-sm text-destructive">{errorMessage(create.error)}</span>
            )}
        </div>
    );
}

function FeedbackSample({
    row,
    baseUrl,
    keyValue,
}: {
    row: ModelRow;
    baseUrl: string;
    keyValue: string;
}) {
    const detail = useModel(row.kind === "custom" ? row.key : "");
    const kept = detail.data?.request_bodies.kept ?? false;
    return (
        <CodeBlock
            code={feedbackCurl(baseUrl, row.key, keyValue, kept)}
            language="bash"
            title="POST /v1/feedback"
            copyLabel="Copy the feedback call"
        />
    );
}

function Feedback({
    row,
    baseUrl,
    keyValue,
}: {
    row: ModelRow;
    baseUrl: string;
    keyValue: string;
}) {
    const [open, setOpen] = useState(false);
    return (
        <Collapsible open={open} onOpenChange={setOpen} className="flex flex-col gap-3">
            <CollapsibleTrigger className="self-start font-normal text-muted-foreground hover:text-foreground">
                Rate answers from your app; corrections become training data
            </CollapsibleTrigger>
            <CollapsibleContent>
                {open && <FeedbackSample row={row} baseUrl={baseUrl} keyValue={keyValue} />}
            </CollapsibleContent>
        </Collapsible>
    );
}

function useLiveCheck(model: string, baseUrl: string, secret: string | null, open: boolean) {
    const newest = useNewestRequest(model, open);
    const baseline = useRef<number | null | undefined>(undefined);
    const [test, setTest] = useState<TestResult | null>(null);
    const send = useMutation({
        mutationFn: () => sendTest(baseUrl, model, secret ?? ""),
        onSuccess: (result) => {
            setTest(result);
            void newest.refetch();
        },
        onError: (error) =>
            setTest({ ok: false, message: errorMessage(error) ?? "The call failed." }),
    });
    useEffect(() => {
        if (!open) {
            baseline.current = undefined;
            setTest(null);
        }
    }, [open]);
    const latest = newest.data?.items[0];
    if (baseline.current === undefined && newest.data) {
        baseline.current = latest?.id ?? null;
    }
    const arrived =
        latest && baseline.current !== undefined && latest.id !== baseline.current ? latest : null;
    return { arrived, test, send };
}

type LiveCheckState = ReturnType<typeof useLiveCheck>;

function StatusLine({
    tone,
    icon,
    text,
    detail,
}: {
    tone: string;
    icon: ReactNode;
    text: string;
    detail?: string | null;
}) {
    return (
        <div className="flex min-w-0 items-start gap-2.5">
            <span className={cn("flex h-5 shrink-0 items-center", tone)}>{icon}</span>
            <div className="flex min-w-0 flex-col gap-0.5">
                <span className={cn("truncate", tone)}>{text}</span>
                {detail && (
                    <span className="truncate text-sm text-muted-foreground tabular-nums">
                        {detail}
                    </span>
                )}
            </div>
        </div>
    );
}

function LiveStatus({
    row,
    check,
    canTest,
}: {
    row: ModelRow;
    check: LiveCheckState;
    canTest: boolean;
}) {
    const { arrived, test } = check;
    if (test && !test.ok) {
        return (
            <StatusLine
                tone="text-destructive"
                icon={<IconCircleX aria-hidden="true" className="size-4" />}
                text={test.message}
            />
        );
    }
    if (arrived || test?.ok) {
        const latency = arrived ? `${Math.round(arrived.latency_ms)} ms` : null;
        const detail = test?.ok
            ? [test.answer ? `Answered “${test.answer}”` : "Answered", latency ?? `${test.ms} ms`]
            : [latency, arrived?.key_name ? `key ${arrived.key_name}` : null];
        return (
            <StatusLine
                tone="text-success"
                icon={<IconCircleCheck aria-hidden="true" className="size-4" />}
                text={arrived ? "Connected: a request arrived" : "Connected"}
                detail={detail.filter(Boolean).join(" · ")}
            />
        );
    }
    const deployed = isDeployed(row);
    return (
        <StatusLine
            tone="text-muted-foreground"
            icon={<StatusDot state={deployed ? "live" : "stopped"} />}
            text={deployed ? "Waiting for the first request…" : "Not deployed yet"}
            detail={
                deployed
                    ? canTest
                        ? "Run the code above, or send a test request."
                        : "Run the code above; this turns green when the call arrives."
                    : "Calls are refused until you deploy it."
            }
        />
    );
}

function blockedReason(row: ModelRow, secret: string | null, build: boolean): string | null {
    if (!isDeployed(row)) {
        return "Deploy it first; calls are refused until then.";
    }
    if (secret) {
        return null;
    }
    return build
        ? "Create a key first; the test uses it."
        : "The test needs a key created here; run the code with yours instead.";
}

function LiveCheck({
    row,
    check,
    secret,
}: {
    row: ModelRow;
    check: LiveCheckState;
    secret: string | null;
}) {
    const can = useCan();
    const blocked = blockedReason(row, secret, can.build);
    const { send } = check;
    return (
        <div className="flex min-w-0 items-center justify-between gap-4 rounded-md border py-2.5 pr-2.5 pl-3">
            <div aria-live="polite" className="min-w-0 flex-1">
                <LiveStatus row={row} check={check} canTest={!blocked} />
            </div>
            {blocked ? (
                <BlockedButton reason={blocked} variant="outline">
                    <IconSend aria-hidden="true" />
                    Send test request
                </BlockedButton>
            ) : (
                <Button
                    type="button"
                    variant="outline"
                    loading={send.isPending}
                    onClick={() => send.mutate()}
                >
                    <IconSend aria-hidden="true" />
                    Send test request
                </Button>
            )}
        </div>
    );
}

function useSampleModel(row: ModelRow | null, key: KeyCreated | null): string {
    const choices = useChoices();
    return row?.key ?? key?.models[0]?.key ?? choices[0]?.key ?? MODEL_PLACEHOLDER;
}

function ApiPanel({
    row,
    model,
    baseUrl,
    secret,
    check,
}: {
    row: ModelRow | null;
    model: string;
    baseUrl: string;
    secret: string | null;
    check: LiveCheckState;
}) {
    return (
        <div className="flex min-w-0 flex-col gap-4">
            <Endpoint baseUrl={baseUrl} model={model} />
            <HarnessConfigs baseUrl={baseUrl} model={model} keyValue={secret} hint={false} />
            {row && (
                <>
                    <Feedback row={row} baseUrl={baseUrl} keyValue={secret ?? KEY_PLACEHOLDER} />
                    <LiveCheck row={row} check={check} secret={secret} />
                </>
            )}
        </div>
    );
}

function AgentKey({
    agent,
    onCreated,
}: {
    agent: { id: string; label: string };
    onCreated: (key: KeyCreated) => void;
}) {
    const can = useCan();
    const refreshKeys = useRefreshKeys();
    const create = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/keys", {
                    body: {
                        name: keyName(agent.id),
                        all_models: true,
                        models: [],
                        role: "builder",
                    },
                }),
            ),
        onSuccess: async (created) => {
            onCreated(created);
            await refreshKeys();
        },
    });
    if (!can.build) {
        return (
            <p className="text-sm text-muted-foreground">
                Ask a Builder or an Admin for a key with agent access, and use it in place of{" "}
                <span className="font-mono text-foreground">{KEY_PLACEHOLDER}</span>.
            </p>
        );
    }
    return (
        <div className="flex min-w-0 flex-col gap-2">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <Button type="button" loading={create.isPending} onClick={() => create.mutate()}>
                    <IconKey aria-hidden="true" />
                    Create a key for {agent.label}
                </Button>
                <span className="text-sm text-muted-foreground">
                    Builder access to all models, filled into the setup below.
                </span>
            </div>
            {create.error && (
                <span className="text-sm text-destructive">{errorMessage(create.error)}</span>
            )}
        </div>
    );
}

function AgentPanel({
    origin,
    made,
    onCreated,
}: {
    origin: string;
    made: KeyCreated | null;
    onCreated: (key: KeyCreated) => void;
}) {
    const ready = made?.role ? made : null;
    return (
        <div className="flex min-w-0 flex-col gap-4">
            {made && !made.role && (
                <p className="text-sm text-muted-foreground">
                    This key calls /v1 only, so agents cannot use it. Create a key for your agent
                    instead.
                </p>
            )}
            <McpConfigs
                origin={origin}
                keyValue={ready ? ready.secret : KEY_PLACEHOLDER}
                keyAction={
                    ready ? undefined : (agent) => <AgentKey agent={agent} onCreated={onCreated} />
                }
            />
        </div>
    );
}

export function ConnectDialog({
    open,
    onOpenChange,
    row = null,
    created = null,
    agentOnly = false,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    row?: ModelRow | null;
    created?: KeyCreated | null;
    agentOnly?: boolean;
}) {
    const origin = window.location.origin;
    const baseUrl = `${origin}/v1`;
    const [made, setMade] = useState<KeyCreated | null>(null);
    const key = created ?? made;
    const secret = key?.secret ?? null;
    const model = useSampleModel(row, key);
    const [tab, setTab] = useState<Tab>("api");
    const check = useLiveCheck(model, baseUrl, secret, open && row !== null);
    useEffect(() => {
        if (open) {
            setTab(agentOnly || created?.role ? "agent" : "api");
        }
    }, [open, created, agentOnly]);
    const close = () => {
        setMade(null);
        onOpenChange(false);
    };
    const title = agentOnly
        ? "Connect an agent"
        : row
          ? `Connect to ${row.name}`
          : `Connect with ${key?.name ?? "a key"}`;
    return (
        <Dialog open={open} onOpenChange={(next) => (next ? onOpenChange(true) : close())}>
            <DialogContent className="flex flex-col gap-0 p-0 sm:max-w-3xl">
                <DialogHeader className="gap-3 border-b p-7 pb-6">
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription>
                        Call it from code over the OpenAI-compatible API, or let an agent drive
                        minibrain over MCP.
                    </DialogDescription>
                    <div className="pt-2 empty:hidden">
                        <KeyArea row={row} secret={secret} onCreated={setMade} onLeave={close} />
                    </div>
                </DialogHeader>
                <Tabs
                    value={tab}
                    onValueChange={(next) => setTab(next === "agent" ? "agent" : "api")}
                    className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-7 py-panel-gap"
                >
                    <TabsList aria-label="Connect with">
                        <TabsTrigger value="api" className="px-3">
                            API
                        </TabsTrigger>
                        <TabsTrigger value="agent" className="px-3">
                            Agent (MCP)
                        </TabsTrigger>
                    </TabsList>
                    <TabsContent value="api">
                        <ApiPanel
                            row={row}
                            model={model}
                            baseUrl={baseUrl}
                            secret={secret}
                            check={check}
                        />
                    </TabsContent>
                    <TabsContent value="agent">
                        <AgentPanel origin={origin} made={key} onCreated={setMade} />
                    </TabsContent>
                </Tabs>
                <DialogFooter className="border-t px-7 py-4 sm:justify-between">
                    <Button variant="ghost" asChild>
                        <Link href={API_REFERENCE_PATH} onClick={close}>
                            <IconBook aria-hidden="true" />
                            API reference
                        </Link>
                    </Button>
                    <Button onClick={close}>
                        <IconCheck aria-hidden="true" />
                        Done
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
