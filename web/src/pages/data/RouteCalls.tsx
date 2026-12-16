import { IconPlus, IconRoute, IconX } from "@tabler/icons-react";
import { useMutation } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    EmptyState,
    Input,
    Label,
    Link,
    RadioGroup,
    RadioGroupItem,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import {
    type DatasetSummary,
    type SourceAdded,
    type SourceSummary,
    api,
    unwrap,
} from "~/api/client";
import { useRouteCalls, useUpstreamRoutes } from "~/api/upstreamQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, Stat } from "~/components/Section";
import { SkeletonText } from "~/components/Skeletons";
import { TermsWarning } from "~/components/TermsWarning";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { ProviderMark } from "~/pages/models/detail/evaluation/references";
import { usesSource } from "./catalogue";
import { useDataRefresh, useSourceNameProblem } from "./parts";

const SETTINGS_PATH = "/settings/reference-models#upstream-routes";

function startOf(day: string): string | null {
    return day ? new Date(`${day}T00:00:00`).toISOString() : null;
}

function endOf(day: string): string | null {
    if (!day) {
        return null;
    }
    const next = new Date(`${day}T00:00:00`);
    next.setDate(next.getDate() + 1);
    return next.toISOString();
}

function shortDate(value: string): string {
    return new Date(value).toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
    });
}

export function callsText(source: SourceSummary): string | null {
    const origin = source.upstream;
    if (!origin) {
        return null;
    }
    const since = origin.since ? shortDate(origin.since) : "First call";
    return `${since} to ${shortDate(origin.until)}`;
}

const ANSWERS = [
    { value: "drop", label: "Keep the inputs, answer them again" },
    { value: "keep", label: "Keep the reference model's answers" },
] as const;

type Answers = (typeof ANSWERS)[number]["value"];

function CallCount({
    route,
    since,
    until,
    answers,
}: { route: number; since: string; until: string; answers: Answers }) {
    const calls = useRouteCalls(route, startOf(since), endOf(until));
    if (!calls.data) {
        return calls.error ? (
            <ErrorLine error={calls.error} />
        ) : (
            <SkeletonText label="Counting the calls" lines={1} />
        );
    }
    const { calls: answered, kept } = calls.data;
    const left = answered - kept;
    return (
        <p className={kept === 0 ? "text-destructive" : "text-muted-foreground"}>
            {kept === 0
                ? `No call in this range kept its input and answer${answered > 0 ? ` (${count(answered)} answered without content)` : ""}. Turn on Keep request inputs and answers for the route, and add the calls once some come in.`
                : `${count(kept)} ${kept === 1 ? "call" : "calls"} with their input and answer will be copied${answers === "drop" ? ", inputs only" : ""}${left > 0 ? `; ${count(left)} without content are left out` : ""}.`}
        </p>
    );
}

export function AddRouteCallsDialog({
    open,
    onOpenChange,
    onAdded,
}: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    onAdded: (source: SourceAdded) => void;
}) {
    const can = useCan();
    const refresh = useDataRefresh();
    const routes = useUpstreamRoutes(open);
    const list = routes.data?.routes ?? [];
    const [picked, setPicked] = useState<number | null>(null);
    const [since, setSince] = useState("");
    const [until, setUntil] = useState("");
    const [name, setName] = useState("");
    const [answersPicked, setAnswers] = useState<Answers | null>(null);
    const nameProblem = useSourceNameProblem(name);
    const route = picked ?? list[0]?.id ?? null;
    const restricted = list.find((item) => item.id === route)?.terms_warning ?? null;
    const answers = answersPicked ?? (restricted ? "drop" : "keep");
    const warning = answers === "keep" ? restricted : null;
    const close = () => {
        onOpenChange(false);
        setPicked(null);
        setSince("");
        setUntil("");
        setName("");
        setAnswers(null);
    };
    const add = useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/sources/upstream-route", {
                    body: {
                        route_id: route ?? 0,
                        since: startOf(since),
                        until: endOf(until),
                        name: name.trim() || null,
                        keep_answers: answers === "keep",
                    },
                }),
            ),
        onSuccess: async (source) => {
            await refresh();
            close();
            onAdded(source);
        },
    });
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form
                    className="flex flex-col gap-6"
                    noValidate
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (!nameProblem && route !== null) {
                            add.mutate();
                        }
                    }}
                >
                    <DialogHeader>
                        <DialogTitle>Add upstream route calls</DialogTitle>
                        <DialogDescription>
                            Copies the inputs of the calls apps made through an upstream route into
                            a source, with the reference model's answers or for a reference model of
                            your choice to answer again, so a model of your own can learn from them.
                            Later calls do not change it.
                        </DialogDescription>
                    </DialogHeader>
                    {routes.data && list.length === 0 ? (
                        <p className="text-muted-foreground">
                            {"No upstream route yet. "}
                            {can.admin ? (
                                <Link href={SETTINGS_PATH} className="text-primary hover:underline">
                                    Add one in Settings
                                </Link>
                            ) : (
                                "An admin adds them under Settings › Reference models."
                            )}
                        </p>
                    ) : (
                        <FormRows>
                            <FormRow id="calls-route" label="Route">
                                <FormControl width="full">
                                    <Select
                                        value={route === null ? undefined : String(route)}
                                        onValueChange={(value) =>
                                            setPicked(value ? Number(value) : null)
                                        }
                                    >
                                        <SelectTrigger id="calls-route" className="w-full">
                                            <SelectValue placeholder="Pick a route" />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {list.map((item) => (
                                                <SelectItem key={item.id} value={String(item.id)}>
                                                    <span className="flex items-center gap-2">
                                                        {item.provider && (
                                                            <ProviderMark
                                                                provider={item.provider}
                                                            />
                                                        )}
                                                        <span className="font-mono">
                                                            {item.name}
                                                        </span>
                                                    </span>
                                                </SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>
                                </FormControl>
                            </FormRow>
                            <FormRow
                                id="calls-since"
                                label="From"
                                detail="Empty starts at the first call."
                            >
                                <FormControl width="short">
                                    <Input
                                        id="calls-since"
                                        type="date"
                                        value={since}
                                        max={until || undefined}
                                        className="tabular-nums"
                                        onChange={(event) => setSince(event.target.value)}
                                    />
                                </FormControl>
                            </FormRow>
                            <FormRow id="calls-until" label="To" detail="Empty ends now.">
                                <FormControl width="short">
                                    <Input
                                        id="calls-until"
                                        type="date"
                                        value={until}
                                        min={since || undefined}
                                        className="tabular-nums"
                                        onChange={(event) => setUntil(event.target.value)}
                                    />
                                </FormControl>
                            </FormRow>
                            <FormRow
                                id="calls-answers"
                                label="Answers"
                                detail={
                                    answers === "drop"
                                        ? "Label the rows afterwards; answers wait for review."
                                        : "Copied as the provider gave them."
                                }
                                tip="Keeping only the inputs never stores the provider's answers. Label the rows with an open-weight reference model, such as gpt-oss-120b, Qwen or DeepSeek, and review its answers on Feedback."
                            >
                                <RadioGroup
                                    value={answers}
                                    onValueChange={(value) => setAnswers(value as Answers)}
                                    aria-label="Answers"
                                    className="flex flex-col gap-2"
                                >
                                    {ANSWERS.map((option) => (
                                        <Label
                                            key={option.value}
                                            className="flex items-center gap-2 font-normal"
                                        >
                                            <RadioGroupItem value={option.value} />
                                            {option.label}
                                        </Label>
                                    ))}
                                </RadioGroup>
                            </FormRow>
                            <FormRow
                                id="calls-name"
                                label="Name"
                                detail="Optional."
                                align={nameProblem ? "start" : undefined}
                            >
                                <FormControl width="full" error={nameProblem ?? undefined}>
                                    <Input
                                        id="calls-name"
                                        value={name}
                                        maxLength={120}
                                        aria-invalid={nameProblem ? true : undefined}
                                        onChange={(event) => setName(event.target.value)}
                                    />
                                </FormControl>
                            </FormRow>
                        </FormRows>
                    )}
                    {route !== null && (
                        <CallCount route={route} since={since} until={until} answers={answers} />
                    )}
                    {warning && <TermsWarning text={warning} />}
                    <ErrorLine error={routes.error ?? add.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            <IconX aria-hidden="true" />
                            Cancel
                        </Button>
                        <Button
                            type="submit"
                            disabled={route === null || !!nameProblem}
                            loading={add.isPending}
                        >
                            <IconPlus aria-hidden="true" />
                            Add calls
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

export function RouteCallsGroup({
    sources,
    datasets,
    action,
}: {
    sources: SourceSummary[];
    datasets: DatasetSummary[];
    action?: ReactNode;
}) {
    const can = useCan();
    const routes = useUpstreamRoutes();
    const members = sources.filter((source) => source.kind === "route");
    const used = datasets.filter((dataset) =>
        members.some((source) => usesSource(dataset, source.id)),
    );
    const rows = members.reduce((sum, source) => sum + (source.upstream?.rows ?? 0), 0);
    const none = routes.data !== undefined && routes.data.routes.length === 0;
    return (
        <div className="flex flex-col gap-6">
            <header className="flex items-start justify-between gap-6">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h2 className="text-2xl font-semibold">Upstream routes</h2>
                    <p className="text-muted-foreground">
                        Calls apps made through an upstream route, with the reference model's
                        answers, copied for a range of time. Train a model of your own on them and
                        compare it with the reference model.
                    </p>
                </div>
                {action}
            </header>
            <div className="flex flex-wrap gap-x-8 gap-y-3">
                <Stat label="Sources" value={count(members.length)} />
                <Stat label="Datasets" value={count(used.length)} />
                <Stat label="Calls" value={count(rows)} />
            </div>
            {none && (
                <EmptyState
                    variant="panel"
                    title="No upstream routes yet"
                    className="mx-0 mt-0"
                    action={
                        can.admin ? (
                            <Button asChild variant="outline" className="mt-3">
                                <Link href={SETTINGS_PATH}>
                                    <IconRoute aria-hidden="true" />
                                    Open reference models
                                </Link>
                            </Button>
                        ) : undefined
                    }
                >
                    An admin adds a route to a reference model under Settings, Reference models.
                    Apps then call it by name and their calls land here.
                </EmptyState>
            )}
        </div>
    );
}
