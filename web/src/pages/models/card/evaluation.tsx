import { IconGauge } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import { type CompareColumn, type CompareRow, CompareTable, DataGrid } from "obp-ui";
import { Facts } from "~/components/Facts";
import { HeadlineTable } from "~/components/HeadlineTable";
import { MeasuredOn } from "~/components/MeasuredOn";
import { PanelSection, Stat } from "~/components/Section";
import { costText, deviceTime, headline, money, priced } from "~/lib/cost";
import { count, milliseconds, percent } from "~/lib/format";
import { gpuTime } from "~/lib/traffic";
import { EndsGrid, FOLDED_LABELS, type ListColumn, useFolded } from "../cardLists";
import {
    type ModelCard,
    Mono,
    Muted,
    NO_DATA,
    Numeric,
    Panel,
    type Schemas,
    Subhead,
    decimal,
    points,
    runFacts,
    scoreWord,
} from "./parts";

type LabelScore = Schemas["CardLabelScore"];

type Confusion = Schemas["CardConfusion"];

type Comparison = Schemas["CardComparison"];

export const KIND_NAMES: Record<string, string> = {
    lora: "Trained (LoRA)",
    full: "Trained (full weights)",
    prompt: "Prompt-only",
};

type Compared = { id: string; header: string; comparison: Comparison };

function comparedVersions(card: ModelCard): Compared[] {
    const baseline = card.evaluation.prompt_only;
    const previous = card.evaluation.previous;
    const found: Compared[] = [];
    if (baseline) {
        found.push({
            id: "prompt",
            header: `Prompt-only v${baseline.number}`,
            comparison: baseline,
        });
    }
    if (previous && previous.number !== baseline?.number) {
        found.push({
            id: "previous",
            header: `Previous v${previous.number}`,
            comparison: previous,
        });
    }
    return found;
}

type Metric = {
    id: string;
    label: string;
    mine: number | null | undefined;
    pick: (comparison: Comparison) => number | null | undefined;
    show: (value: number | null | undefined) => string;
    better: "higher" | "lower";
};

function metricRow(metric: Metric, others: Compared[]): CompareRow {
    const entries = [
        { key: "this", value: metric.mine },
        ...others.map((other) => ({ key: other.id, value: metric.pick(other.comparison) })),
    ];
    const values = entries.map((entry) => entry.value);
    return {
        id: metric.id,
        label: metric.label,
        cells: entries.map((entry) => <Numeric key={entry.key} value={metric.show(entry.value)} />),
        values,
        differs: new Set(values.map(String)).size > 1,
        formatDelta: metric.show === percent ? points : undefined,
        better: metric.better,
    };
}

function metrics(card: ModelCard): Metric[] {
    const evaluation = card.evaluation;
    const word = scoreWord(card);
    return [
        {
            id: "accuracy",
            label: `Held-out ${word}`,
            mine: evaluation.held_out?.accuracy,
            pick: (other) => other.held_out_accuracy,
            show: percent,
            better: "higher",
        },
        {
            id: "f1",
            label: "Held-out macro F1",
            mine: evaluation.held_out?.macro_f1,
            pick: (other) => other.held_out_macro_f1,
            show: decimal,
            better: "higher",
        },
        {
            id: "test",
            label: `Test set ${word}`,
            mine: evaluation.test_set?.accuracy,
            pick: (other) => other.test_accuracy,
            show: percent,
            better: "higher",
        },
        {
            id: "p50",
            label: "Latency p50",
            mine: evaluation.latency_p50_ms,
            pick: (other) => other.latency_p50_ms,
            show: milliseconds,
            better: "lower",
        },
        {
            id: "p95",
            label: "Latency p95",
            mine: evaluation.latency_p95_ms,
            pick: (other) => other.latency_p95_ms,
            show: milliseconds,
            better: "lower",
        },
    ];
}

function costRow(card: ModelCard, others: Compared[]): CompareRow {
    const costs = [card.evaluation.cost, ...others.map((other) => other.comparison.cost)];
    const currency = costs.find((cost) => cost?.currency)?.currency;
    const allPriced = Boolean(currency) && costs.every((cost) => cost?.per_1m != null);
    const values = costs.map((cost) =>
        cost ? (allPriced ? cost.per_1m : cost.device_seconds_per_1m) : null,
    );
    return {
        id: "cost",
        label: allPriced ? "Cost / 1M tokens" : "GPU time / 1M tokens",
        cells: costs.map((cost, index) => (
            <Numeric
                key={index === 0 ? "this" : others[index - 1]?.id}
                value={allPriced ? costText(cost) : deviceTime(cost)}
            />
        )),
        values,
        differs: new Set(values.map(String)).size > 1,
        formatDelta:
            allPriced && currency
                ? (amount) => money(amount, currency)
                : (amount) => gpuTime(amount),
        better: "lower",
    };
}

function ComparisonTable({ card }: { card: ModelCard }) {
    const others = comparedVersions(card);
    if (others.length === 0) {
        return <Muted>No earlier scored version to compare with.</Muted>;
    }
    const theirs = others.map((other) => other.comparison);
    const columns: CompareColumn[] = [
        { id: "this", header: `This version (v${card.version.number})`, label: "This version" },
        ...others.map((other) => ({ id: other.id, header: other.header, label: other.header })),
    ];
    const rows: CompareRow[] = [
        {
            id: "kind",
            label: "Kind",
            cells: [card.version.kind, ...theirs.map((other) => other.kind)].map(
                (kind) => KIND_NAMES[kind] ?? kind,
            ),
        },
        {
            id: "data",
            label: "Data",
            cells: [
                "This data",
                ...theirs.map((other) => (other.same_data ? "Same data" : "Other data")),
            ],
        },
        ...metrics(card).map((metric) => metricRow(metric, others)),
        costRow(card, others),
    ];
    return (
        <CompareTable
            label="Comparison with earlier versions"
            columns={columns}
            sections={[{ id: "scores", rows }]}
            baseline="this"
            columnWidth="11rem"
        />
    );
}

const LABEL_COLUMNS: ListColumn<LabelScore>[] = [
    {
        header: "Label",
        description: "One answer from the model's label set.",
        value: (row) => row.label,
        render: (row) => <Mono>{row.label}</Mono>,
    },
    {
        header: "Held-out rows",
        description: "Held-out rows whose expected answer is this label.",
        value: (row) => row.support,
        render: (row) => <Numeric value={count(row.support)} />,
    },
    {
        header: "Predicted",
        description: "Held-out rows the version answered with this label, right or wrong.",
        value: (row) => row.predicted,
        render: (row) => <Numeric value={count(row.predicted)} />,
    },
    {
        header: "Precision",
        description:
            "Of the rows it answered with this label, the share where this label was right.",
        value: (row) => row.precision ?? -1,
        render: (row) => <Numeric value={percent(row.precision)} />,
    },
    {
        header: "Recall",
        description:
            "Of the rows whose expected answer is this label, the share it answered with this label.",
        value: (row) => row.recall ?? -1,
        render: (row) => <Numeric value={percent(row.recall)} />,
    },
    {
        header: "F1",
        description: "The balance of precision and recall, from 0 to 1.",
        value: (row) => row.f1 ?? -1,
        render: (row) => <Numeric value={decimal(row.f1)} />,
    },
];

function bySupport(scores: LabelScore[]): LabelScore[] {
    return [...scores].sort((a, b) => b.support - a.support || a.label.localeCompare(b.label));
}

const CONFUSION_COLUMNS: ColumnDef<Confusion, unknown>[] = [
    {
        header: "Expected",
        meta: { description: "The label the held-out row should get." },
        accessorKey: "expected",
        cell: (info) => <Mono>{String(info.getValue())}</Mono>,
    },
    {
        header: "Answered",
        meta: {
            description:
                "The label the version gave instead; Not a label when its answer was none of the labels.",
        },
        accessorFn: (item) => item.predicted ?? "",
        cell: (info) =>
            info.row.original.predicted ? (
                <Mono>{info.row.original.predicted}</Mono>
            ) : (
                <span className="text-muted-foreground">Not a label</span>
            ),
    },
    {
        header: "Rows",
        meta: { description: "Held-out rows with this mistake." },
        accessorKey: "count",
        cell: (info) => <Numeric value={count(info.row.original.count)} />,
    },
];

function confusionKey(item: Confusion): string {
    return `${item.expected}→${item.predicted ?? ""}`;
}

function cardHeadline(card: ModelCard): string | null {
    const baseline = card.evaluation.prompt_only;
    if (!baseline) {
        return null;
    }
    return headline(
        { number: baseline.number, score: baseline.held_out_accuracy, cost: baseline.cost },
        {
            number: card.version.number,
            score: card.evaluation.held_out?.accuracy,
            cost: card.evaluation.cost,
        },
    );
}

const EVALUATION_TITLE = {
    anchor: "evaluation",
    icon: IconGauge,
    title: "Evaluation",
    description: "Scores on rows the model never trained on: the held-out split and the test set.",
};

function Confusions({ rows }: { rows: Confusion[] }) {
    const folded = useFolded(rows);
    return (
        <div className="flex flex-col gap-1.5">
            <DataGrid
                columns={CONFUSION_COLUMNS}
                rows={folded.rows}
                getRowId={confusionKey}
                empty="Every held-out row was answered correctly."
            />
            {folded.toggle}
        </div>
    );
}

export function EvaluationSection({ card }: { card: ModelCard }) {
    if (!card.training_data && !card.evaluation.golden_set) {
        return (
            <PanelSection {...EVALUATION_TITLE}>
                <Muted>{NO_DATA}</Muted>
            </PanelSection>
        );
    }
    return <Evaluation card={card} />;
}

function Evaluation({ card }: { card: ModelCard }) {
    const evaluation = card.evaluation;
    const held = evaluation.held_out;
    const summary = evaluation.headline?.text ?? cardHeadline(card);
    const labels = evaluation.per_label ?? [];
    const headline = evaluation.headline;
    return (
        <PanelSection {...EVALUATION_TITLE} bare>
            <Panel>
                {!evaluation.scored && <p className="pb-3 text-warning">Not scored yet.</p>}
                {summary && <p className="pb-3 text-base font-semibold tabular-nums">{summary}</p>}
                {evaluation.target && (
                    <p
                        className={
                            evaluation.target.met === false
                                ? "pb-3 text-muted-foreground"
                                : "pb-3 text-success"
                        }
                    >
                        {evaluation.target.text}
                    </p>
                )}
                <div className="flex flex-wrap gap-x-8 gap-y-4">
                    <Stat label="Held-out rows" value={count(held?.examples)} />
                    <Stat label={`Held-out ${scoreWord(card)}`} value={percent(held?.accuracy)} />
                    <Stat label="Macro F1" value={decimal(held?.macro_f1)} />
                    <Stat label="Not a label" value={percent(held?.invalid_rate)} />
                    <Stat label="Test set" value={percent(evaluation.test_set?.accuracy)} />
                    {evaluation.golden_set && (
                        <Stat
                            label="Golden set"
                            value={`v${evaluation.golden_set.number} · ${count(evaluation.golden_set.examples)} examples`}
                        />
                    )}
                    <Stat label="p50" value={milliseconds(evaluation.latency_p50_ms)} />
                    <Stat label="p95" value={milliseconds(evaluation.latency_p95_ms)} />
                    <Stat label="GPU time / 1M tokens" value={deviceTime(evaluation.cost)} />
                    {priced(evaluation.cost) && (
                        <Stat label="Cost / 1M tokens" value={costText(evaluation.cost)} />
                    )}
                </div>
                {evaluation.cost?.device_name && (
                    <p className="pt-3 text-sm text-muted-foreground">
                        <MeasuredOn cost={evaluation.cost} />
                    </p>
                )}
                {headline && (headline.live || headline.baseline || headline.reference) && (
                    <div className="pt-4">
                        <HeadlineTable
                            version={headline.version}
                            live={headline.live}
                            baseline={headline.baseline}
                            reference={headline.reference}
                        />
                    </div>
                )}
                <div className="pt-4">
                    <Facts items={runFacts(evaluation.run)} />
                </div>
            </Panel>
            <Subhead
                title="Comparison"
                caption="Against the latest earlier prompt-only version and the version before."
            />
            <ComparisonTable card={card} />
            <Subhead
                title="Per label"
                caption={
                    labels.length > FOLDED_LABELS
                        ? "Held-out precision, recall and F1: the 10 labels with the most held-out rows and the 10 with the fewest."
                        : "Held-out precision, recall and F1 for each label."
                }
            />
            {evaluation.per_label ? (
                <EndsGrid
                    columns={LABEL_COLUMNS}
                    rows={bySupport(labels)}
                    getRowId={(item) => item.label}
                    noun="labels"
                />
            ) : (
                <Muted>Per-label scores were not recorded for this version.</Muted>
            )}
            <Subhead
                title="Confusions"
                caption="Held-out rows answered with the wrong label, most frequent first."
            />
            {evaluation.confusion ? (
                <Confusions rows={evaluation.confusion} />
            ) : (
                <Muted>Confusions were not recorded for this version.</Muted>
            )}
        </PanelSection>
    );
}
