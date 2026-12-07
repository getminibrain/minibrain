import { IconChevronRight } from "@tabler/icons-react";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { Link, cn } from "obp-ui";
import type { ReactNode } from "react";
import type { ModelRow, ModelVersionRow } from "~/api/client";
import { Muted } from "~/components/Muted";
import {
    VersionState,
    versionState,
    versionStateLabel,
    versionStateRank,
} from "~/components/StatusBadge";
import { When } from "~/components/When";
import { ModelAvatar } from "~/components/avatar/ModelAvatar";
import { costSortValue, costText } from "~/lib/cost";
import { milliseconds, percent, pointsSize } from "~/lib/format";
import { metricName } from "~/lib/metrics";
import { methodShort } from "~/lib/trainingMethods";
import {
    type Group,
    type Line,
    byPriority,
    change,
    lineKey,
    measureOf,
    moved,
    scoredTime,
} from "./lines";

export type GridRow =
    | { id: string; type: "model"; group: Group; open: boolean }
    | { id: string; type: "version"; line: Line; nested: boolean };

type Value = string | number;

const KIND_NAMES: Record<string, string> = { prompt: "Prompt-only" };

export const COST_INFO =
    "Measured GPU time per 1M prompt and output tokens on held-out requests, times the pool's price per hour from Settings. Without a price, the GPU time itself.";

const SCORE_DESCRIPTION =
    "Each version's main measure on held-out rows it never trained on; a model's row names the measure.";

const VERSION_INFO =
    "A collapsed model shows its latest candidate: the newest scored version newer than the live one, or else the newest in progress. Open the model to list every version.";

const GROUPED_VERSION =
    "The version the row's figures are for: collapsed, the latest candidate newer than the live one.";

const SINGLE_VERSION = "The version the row's figures are for; it opens the version's details.";

function kindName(version: { kind: string; method?: string | null }): string {
    return KIND_NAMES[version.kind] ?? `Trained · ${methodShort(version.method)}`;
}

function shownLine(row: GridRow): Line | undefined {
    if (row.type === "version") {
        return row.line;
    }
    return row.open ? undefined : row.group.candidate;
}

export function gridRows(groups: Group[], expanded: Set<string>): GridRow[] {
    return groups.flatMap((group): GridRow[] => {
        const open = expanded.has(group.model.key);
        const header: GridRow = { id: group.model.key, type: "model", group, open };
        if (!open) {
            return [header];
        }
        return [
            header,
            ...group.lines.map(
                (line): GridRow => ({ id: lineKey(line), type: "version", line, nested: true }),
            ),
        ];
    });
}

export function flatRows(lines: Line[]): GridRow[] {
    return lines.map((line) => ({ id: lineKey(line), type: "version", line, nested: false }));
}

export function Change({ line }: { line: Line }) {
    const delta = change(line);
    const direction = moved(line);
    if (delta === null || direction === null) {
        return <Muted />;
    }
    const points = pointsSize(delta);
    if (direction === "same") {
        return <span className="tabular-nums text-muted-foreground">Same</span>;
    }
    return direction === "better" ? (
        <span className="tabular-nums text-success">{`+${points} pts`}</span>
    ) : (
        <span className="tabular-nums text-destructive">{`−${points} pts`}</span>
    );
}

function Score({ version, measure }: { version: ModelVersionRow; measure: string | null }) {
    if (version.score === null) {
        return <Muted>{version.status === "ready" ? "Not scored" : "–"}</Muted>;
    }
    const other = Boolean(version.metric) && version.metric !== measure;
    return (
        <span className="whitespace-nowrap tabular-nums">
            {percent(version.score)}
            {other && (
                <span className="text-sm text-muted-foreground">{` ${metricName(version.metric).toLowerCase()}`}</span>
            )}
        </span>
    );
}

function RuleCell({ version }: { version: ModelVersionRow }) {
    if (!version.promotion) {
        return <Muted />;
    }
    if (!version.promotion.scored) {
        return <Muted>Not scored</Muted>;
    }
    return version.promotion.passed ? (
        <span className="text-success">Passes</span>
    ) : (
        <span className="text-warning">Does not pass</span>
    );
}

function ruleRank(promotion: ModelVersionRow["promotion"]): number {
    if (!promotion?.scored) {
        return -1;
    }
    return Number(promotion.passed);
}

function VersionLink({ number, href }: { number: number; href: string }) {
    return (
        <Link href={href} className="tabular-nums text-foreground hover:underline">
            {`v${number}`}
        </Link>
    );
}

function ModelName({
    model,
    href,
    lead,
}: {
    model: ModelRow;
    href?: string;
    lead?: ReactNode;
}) {
    const measure = measureOf(model);
    return (
        <span className="flex min-w-0 items-center gap-2">
            {lead}
            <ModelAvatar name={model.name} avatar={model.avatar} />
            <span className="ml-1 flex min-w-0 flex-col">
                {href ? (
                    <Link
                        href={href}
                        title={model.name}
                        className="line-clamp-2 font-semibold break-words whitespace-normal text-foreground"
                    >
                        {model.name}
                    </Link>
                ) : (
                    <span
                        title={model.name}
                        className="line-clamp-2 font-semibold break-words whitespace-normal text-foreground"
                    >
                        {model.name}
                    </span>
                )}
                <span className="truncate text-sm text-muted-foreground">
                    {measure ? metricName(measure) : "Not scored yet"}
                </span>
            </span>
        </span>
    );
}

function Chevron({ open }: { open: boolean }) {
    return (
        <IconChevronRight
            aria-hidden="true"
            className={cn(
                "size-4 shrink-0 text-muted-foreground transition-transform duration-150 motion-reduce:transition-none",
                open && "rotate-90",
            )}
        />
    );
}

function ModelCell({ row, href }: { row: GridRow; href: (line: Line) => string }) {
    if (row.type === "model") {
        return <ModelName model={row.group.model} lead={<Chevron open={row.open} />} />;
    }
    if (row.nested) {
        return null;
    }
    return <ModelName model={row.line.model} href={href(row.line)} />;
}

function LiveCell({ group, href }: { group: Group; href: (line: Line) => string }) {
    const { model, live } = group;
    if (!live) {
        return <Muted>Nothing live</Muted>;
    }
    return (
        <span className="flex items-baseline gap-2 whitespace-nowrap tabular-nums">
            <Link
                href={href({ model, version: live, live })}
                className="text-muted-foreground hover:text-foreground hover:underline"
            >{`v${live.number}`}</Link>
            <Score version={live} measure={group.measure} />
        </span>
    );
}

function measureFor(row: GridRow): string | null {
    return row.type === "model" ? row.group.measure : measureOf(row.line.model);
}

function VersionCell({ row, href }: { row: GridRow; href: (line: Line) => string }) {
    const line = shownLine(row);
    if (line) {
        return <VersionLink number={line.version.number} href={href(line)} />;
    }
    return row.type === "model" && !row.open ? <Muted>None newer</Muted> : null;
}

const SORTS: Record<string, (line: Line) => Value> = {
    model: (line) => line.model.name.toLowerCase(),
    live: (line) => line.live?.score ?? -1,
    version: (line) => line.version.number,
    kind: (line) => kindName(line.version),
    score: (line) => line.version.score ?? -1,
    rule: (line) => ruleRank(line.version.promotion),
    change: (line) => change(line) ?? Number.NEGATIVE_INFINITY,
    p50: (line) => line.version.latency_p50_ms ?? Number.POSITIVE_INFINITY,
    p95: (line) => line.version.latency_p95_ms ?? Number.POSITIVE_INFINITY,
    cost: (line) => costSortValue(line.version.cost),
    scored: (line) => scoredTime(line.version),
    created: (line) => Date.parse(line.version.created_at),
    status: (line) => versionStateRank(line.version),
};

const MODEL_SORTS = new Set(["model", "live"]);

function compareValues(left: Value, right: Value): number {
    if (typeof left === "number" && typeof right === "number") {
        return Math.sign(left - right) || 0;
    }
    return String(left).localeCompare(String(right));
}

function groupValue(group: Group, id: string): Value | null {
    const line = MODEL_SORTS.has(id) ? group.lines[0] : group.candidate;
    return line ? SORTS[id](line) : null;
}

export function sortGroups(groups: Group[], sorting: SortingState): Group[] {
    const rule = sorting[0];
    if (!rule || !SORTS[rule.id]) {
        return groups;
    }
    const sign = rule.desc ? -1 : 1;
    return [...groups].sort((left, right) => {
        const a = groupValue(left, rule.id);
        const b = groupValue(right, rule.id);
        if (a === null || b === null) {
            return Number(a === null) - Number(b === null) || byPriority(left, right);
        }
        return sign * compareValues(a, b) || byPriority(left, right);
    });
}

type Cell = { row: { original: GridRow } };

function lineCell(render: (line: Line, row: GridRow) => ReactNode) {
    return ({ row }: Cell) => {
        const line = shownLine(row.original);
        return line ? render(line, row.original) : null;
    };
}

function sorted(id: string) {
    return {
        id,
        accessorFn: (row: GridRow) => (row.type === "version" ? SORTS[id](row.line) : 0),
    };
}

export function gridColumns({
    grouped,
    href,
    action,
}: {
    grouped: boolean;
    href: (line: Line) => string;
    action: (line: Line) => ReactNode;
}): ColumnDef<GridRow, unknown>[] {
    const live: ColumnDef<GridRow, unknown>[] = grouped
        ? [
              {
                  ...sorted("live"),
                  header: "Live",
                  meta: { description: "The version serving requests now, and its score." },
                  cell: ({ row }) =>
                      row.original.type === "model" ? (
                          <LiveCell group={row.original.group} href={href} />
                      ) : null,
              },
          ]
        : [];
    return [
        {
            ...sorted("model"),
            header: "Model",
            meta: {
                description:
                    "The model, with the measure its versions are scored by under its name.",
            },
            enableHiding: false,
            cell: ({ row }) => <ModelCell row={row.original} href={href} />,
        },
        ...live,
        {
            ...sorted("version"),
            header: "Version",
            meta: grouped
                ? { info: VERSION_INFO, description: GROUPED_VERSION }
                : { description: SINGLE_VERSION },
            cell: ({ row }) => <VersionCell row={row.original} href={href} />,
        },
        {
            ...sorted("kind"),
            header: "Kind",
            meta: {
                description:
                    "How the version was made: prompt-only, or trained with the method named.",
            },
            cell: lineCell((line) => kindName(line.version)),
        },
        {
            ...sorted("score"),
            header: "Score",
            meta: { description: SCORE_DESCRIPTION },
            cell: lineCell((line, row) => (
                <Score version={line.version} measure={measureFor(row)} />
            )),
        },
        {
            ...sorted("change"),
            header: "vs live",
            meta: { description: "The change in score against the live version, in points." },
            cell: lineCell((line) => <Change line={line} />),
        },
        {
            ...sorted("rule"),
            header: "Deploy rule",
            meta: {
                description:
                    "Whether the version's scores pass the model's deploy rule, the checks before it can go live.",
            },
            cell: lineCell((line) => <RuleCell version={line.version} />),
        },
        {
            ...sorted("p50"),
            header: "p50",
            meta: {
                description:
                    "Median time the version took to answer a held-out row while it was scored.",
            },
            cell: lineCell((line) => (
                <span className="tabular-nums">{milliseconds(line.version.latency_p50_ms)}</span>
            )),
        },
        {
            ...sorted("p95"),
            header: "p95",
            meta: {
                description:
                    "Time within which 95% of the version's answers came while it was scored.",
            },
            cell: lineCell((line) => (
                <span className="tabular-nums">{milliseconds(line.version.latency_p95_ms)}</span>
            )),
        },
        {
            ...sorted("cost"),
            header: "Cost / 1M tokens",
            meta: {
                info: COST_INFO,
                description:
                    "GPU time per 1M prompt and output tokens while scoring, at the pool's price per hour.",
            },
            cell: lineCell((line) => (
                <span className="tabular-nums">{costText(line.version.cost)}</span>
            )),
        },
        {
            ...sorted("scored"),
            header: "Scored",
            meta: { description: "When the version's latest scoring finished." },
            cell: lineCell((line) =>
                line.version.scored_at ? (
                    <When value={line.version.scored_at} className="text-muted-foreground" />
                ) : (
                    <Muted />
                ),
            ),
        },
        {
            ...sorted("created"),
            header: "Created",
            meta: { description: "When the version was made." },
            cell: lineCell((line) => (
                <When value={line.version.created_at} className="text-muted-foreground" />
            )),
        },
        {
            ...sorted("status"),
            header: "Status",
            meta: {
                description: "Live, queued, paused, training, scoring, not deployed or failed.",
            },
            cell: lineCell((line) => <VersionState version={line.version} />),
        },
        {
            id: "actions",
            header: "",
            enableSorting: false,
            enableHiding: false,
            enableResizing: false,
            cell: lineCell((line) => action(line)),
        },
    ];
}

function scoreText(version: ModelVersionRow | undefined): string {
    return version ? `v${version.number} ${percent(version.score)}` : "";
}

export function rowLabelOf(row: GridRow): string {
    if (row.type === "version") {
        const { model, version } = row.line;
        const state = versionStateLabel(versionState(version));
        return `${model.name} v${version.number}, ${percent(version.score)} ${metricName(measureOf(model)).toLowerCase()}, ${state}`;
    }
    const { model, measure, live, candidate } = row.group;
    const serving = live ? `live ${scoreText(live)}` : "nothing live";
    const latest = candidate
        ? `latest ${scoreText(candidate.version)}, ${versionStateLabel(versionState(candidate.version))}`
        : "nothing newer";
    return `${model.name}, ${metricName(measure).toLowerCase()}, ${serving}, ${latest}, ${row.open ? "expanded" : "collapsed"}`;
}
