import { IconBrain, IconPlayerPlay } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Badge,
    Button,
    type CompareRow,
    Link,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    cn,
    useToast,
} from "obp-ui";
import type { ReactNode } from "react";
import { type GeneralAbilityInfo, type VersionInfo, api, unwrap } from "~/api/client";
import { keys } from "~/api/queries";
import { PanelSection, errorMessage } from "~/components/Section";
import { useCan } from "~/lib/access";
import { deltaPoints, percent, points } from "~/lib/format";
import { jobHref } from "~/lib/modelLinks";

const STATE_TEXT: Record<GeneralAbilityInfo["state"], string> = {
    scored: "Scored",
    queued: "Queued",
    running: "Scoring…",
    failed: "Failed",
    none: "Not scored",
};

function generalChange(info: GeneralAbilityInfo | null | undefined): string | null {
    if (!info || info.change === null || info.change === undefined) {
        return null;
    }
    return `${points(info.change)} pts`;
}

function changeTone(info: GeneralAbilityInfo): string {
    if (info.warning) {
        return "text-destructive";
    }
    return (info.change ?? 0) > 0.0005 ? "text-success" : "text-muted-foreground";
}

function DropBadge({ info }: { info: GeneralAbilityInfo | null | undefined }) {
    if (!info?.warning) {
        return null;
    }
    return (
        <Badge variant="warning">{`Dropped over ${points(info.threshold).replace("+", "")} pts`}</Badge>
    );
}

export function GeneralFigure({ version }: { version: VersionInfo }) {
    const info = version.general;
    const change = generalChange(info);
    return (
        <div className="flex min-w-0 flex-col gap-0.5 px-panel py-3">
            <span className="truncate text-sm text-muted-foreground">General ability</span>
            <span className="flex min-w-0 items-baseline gap-x-3">
                {info?.score !== null && info?.score !== undefined ? (
                    <span className="text-xl font-semibold tabular-nums">
                        {percent(info.score)}
                    </span>
                ) : (
                    <span className="text-xl text-muted-foreground">
                        {info ? STATE_TEXT[info.state] : "–"}
                    </span>
                )}
                {info && change && version.kind !== "prompt" && (
                    <span className="text-sm whitespace-nowrap">
                        <span className={cn("tabular-nums", changeTone(info))}>{change}</span>
                        <span className="text-muted-foreground"> vs base</span>
                    </span>
                )}
            </span>
        </div>
    );
}

function useScoreGeneral(slug: string, number: number) {
    const client = useQueryClient();
    const toast = useToast();
    return useMutation({
        mutationFn: () =>
            unwrap(
                api.POST("/api/models/{name}/versions/{number}/general", {
                    params: { path: { name: slug, number } },
                }),
            ),
        onSuccess: (saved) => {
            client.setQueryData<VersionInfo[]>(keys.versions(slug), (old) =>
                old?.map((item) => (item.number === number ? saved : item)),
            );
            return client.invalidateQueries({ queryKey: keys.versions(slug) });
        },
        onError: (error) =>
            toast({ title: "Not started", description: errorMessage(error), tone: "destructive" }),
    });
}

function ScoreButton({ slug, version }: { slug: string; version: VersionInfo }) {
    const can = useCan();
    const start = useScoreGeneral(slug, version.number);
    const info = version.general;
    const needed = !info || info.state === "none" || info.state === "failed" || info.stale;
    if (!can.build || !needed) {
        return null;
    }
    return (
        <Button
            variant="outline"
            disabled={version.status !== "ready"}
            loading={start.isPending}
            onClick={() => start.mutate()}
            title={info?.slow_here ? SLOW_NOTE : undefined}
        >
            <IconPlayerPlay />
            {info?.slow_here ? "Score general ability (hours on CPU)" : "Score general ability"}
        </Button>
    );
}

const SLOW_NOTE =
    "No machine has a GPU: the 600 questions take hours on a CPU, so this runs only when you start it.";

function Fact({ label, children }: { label: string; children: ReactNode }) {
    return (
        <div className="contents">
            <dt className="flex h-6 items-center text-muted-foreground">{label}</dt>
            <dd className="flex h-6 min-w-0 items-center gap-2">{children}</dd>
        </div>
    );
}

function stateLine(info: GeneralAbilityInfo, version: VersionInfo): ReactNode {
    const text = info.stale ? "Scored on an earlier release's set" : STATE_TEXT[info.state];
    if (info.job_id === null || info.job_id === undefined) {
        return <span className="text-muted-foreground">{text}</span>;
    }
    return (
        <Link
            href={jobHref({ id: info.job_id, kind: "general" })}
            className="text-primary hover:underline"
        >
            {version.kind === "prompt" && info.state !== "scored" ? `${text}, on the base` : text}
        </Link>
    );
}

function Facts({ version, info }: { version: VersionInfo; info: GeneralAbilityInfo }) {
    const change = generalChange(info);
    return (
        <dl className="grid grid-cols-[8rem_minmax(0,1fr)] content-start gap-x-4 gap-y-2 p-panel">
            <Fact label={`v${version.number}`}>
                <span className="font-medium tabular-nums">{percent(info.score)}</span>
            </Fact>
            <Fact label="Base">
                <span className="tabular-nums">{percent(info.base_score)}</span>
            </Fact>
            <Fact label="Change">
                {change && version.kind !== "prompt" ? (
                    <>
                        <span className={cn("tabular-nums", changeTone(info))}>{change}</span>
                        <DropBadge info={info} />
                    </>
                ) : (
                    <span className="text-muted-foreground">
                        {version.kind === "prompt" ? "None: it runs on the base weights" : "–"}
                    </span>
                )}
            </Fact>
            <Fact label="Warns past">
                <span className="tabular-nums">{`${points(info.threshold).replace("+", "")} pts`}</span>
            </Fact>
            <Fact label="Run">{stateLine(info, version)}</Fact>
        </dl>
    );
}

function SuiteTable({ version, info }: { version: VersionInfo; info: GeneralAbilityInfo }) {
    return (
        <Table aria-label={`General ability of v${version.number} by set`}>
            <TableHeader>
                <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-panel">Set</TableHead>
                    <TableHead className="text-right">{`v${version.number}`}</TableHead>
                    <TableHead className="text-right">Base</TableHead>
                    <TableHead className="pr-panel text-right">Rows</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {info.suites.map((suite) => (
                    <TableRow key={suite.key} className="h-9 hover:bg-transparent">
                        <TableCell className="pl-panel">
                            <span className="flex flex-col">
                                <span>{suite.label}</span>
                                <span className="text-sm text-muted-foreground">{`${suite.source} · ${suite.licence}`}</span>
                            </span>
                        </TableCell>
                        <TableCell className="text-right">{percent(suite.score)}</TableCell>
                        <TableCell className="text-right">{percent(suite.base_score)}</TableCell>
                        <TableCell className="pr-panel text-right">{suite.rows || "–"}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

export function GeneralAbilitySection({ slug, version }: { slug: string; version: VersionInfo }) {
    const info = version.general;
    return (
        <PanelSection
            icon={IconBrain}
            anchor="general-ability"
            title="General ability"
            tip="A fixed set that ships with the release and runs offline: 200 rows each of instruction following (IFEval), maths word problems (GSM8K) and general knowledge (MMLU), answered without the model's instructions. The base is scored once, on a prompt-only version."
            actions={<ScoreButton slug={slug} version={version} />}
            flush
        >
            {info?.slow_here && info.state === "none" && (
                <p className="border-b px-panel py-3 text-sm text-muted-foreground">{SLOW_NOTE}</p>
            )}
            {info ? (
                <div className="grid grid-cols-2 divide-x">
                    <Facts version={version} info={info} />
                    <SuiteTable version={version} info={info} />
                </div>
            ) : (
                <p className="p-panel text-muted-foreground">Not scored.</p>
            )}
        </PanelSection>
    );
}

function suiteValue(version: VersionInfo, key: string | null): number | null {
    const info = version.general;
    if (!info) {
        return null;
    }
    if (key === null) {
        return info.score ?? null;
    }
    return info.suites.find((suite) => suite.key === key)?.score ?? null;
}

export function generalRows(a: VersionInfo, b: VersionInfo): CompareRow[] {
    const keyed = (a.general?.suites ?? b.general?.suites ?? []).map((suite) => ({
        key: suite.key as string | null,
        label: suite.label,
    }));
    const rows = [{ key: null, label: "General ability" }, ...keyed];
    const scored: CompareRow[] = rows.map((item) => {
        const values = [suiteValue(a, item.key), suiteValue(b, item.key)];
        return {
            id: `general-${item.key ?? "all"}`,
            label: item.label,
            cells: [a, b].map((version, at) => (
                <span key={at === 0 ? "a" : "b"} className="flex items-center gap-2 tabular-nums">
                    {percent(values[at])}
                    {item.key === null && <DropBadge info={version.general} />}
                </span>
            )),
            values,
            differs: values[0] !== values[1],
            formatDelta: deltaPoints,
            better: "higher",
        };
    });
    const base = [a.general?.base_score ?? null, b.general?.base_score ?? null];
    return [
        ...scored,
        {
            id: "general-base",
            label: "Its base",
            cells: base.map((value, at) => (
                <span key={at === 0 ? "a" : "b"} className="tabular-nums">
                    {percent(value)}
                </span>
            )),
            values: base,
            differs: base[0] !== base[1],
        },
    ];
}
