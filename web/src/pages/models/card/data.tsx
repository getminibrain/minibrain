import { IconDatabase } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import { Badge, DataGrid, Link } from "obp-ui";
import { Facts } from "~/components/Facts";
import { PanelSection } from "~/components/Section";
import { count, percent } from "~/lib/format";
import { itemHref } from "../../data/catalogue";
import { EndsGrid, FOLDED_LABELS, type ListColumn } from "../cardLists";
import {
    Hash,
    HashText,
    type ModelCard,
    Mono,
    Muted,
    NONE,
    NO_DATA,
    Numeric,
    Panel,
    type Schemas,
    Subhead,
    type Variant,
    when,
} from "./parts";

type LabelRows = Schemas["CardLabelRows"];

type Source = Schemas["CardSource"];

type Check = Schemas["CardCheck"];

const CHECK_BADGES: Record<string, { variant: Variant; label: string }> = {
    ok: { variant: "success", label: "Passed" },
    warning: { variant: "warning", label: "Warning" },
    blocked: { variant: "destructive", label: "Blocked" },
    off: { variant: "neutral", label: "Off" },
    skipped: { variant: "neutral", label: "Skipped" },
};

const BALANCE_COLUMNS: ListColumn<LabelRows>[] = [
    {
        header: "Label",
        description: "One answer from the model's label set.",
        value: (row) => row.label,
        render: (row) => <Mono>{row.label}</Mono>,
    },
    {
        header: "Rows",
        description: "Rows of the dataset version with this label, over every split.",
        value: (row) => row.rows,
        render: (row) => <Numeric value={count(row.rows)} />,
    },
    {
        header: "Share",
        description: "This label's share of the dataset version's rows.",
        value: (row) => row.share,
        render: (row) => <Numeric value={percent(row.share)} />,
    },
    {
        header: "Train",
        description:
            "Rows with this label in the training split, the rows training fits the adapter to.",
        value: (row) => row.train,
        render: (row) => <Numeric value={count(row.train)} />,
    },
    {
        header: "Held-out",
        description: "Rows with this label set aside for the main score; never trained on.",
        value: (row) => row.held_out,
        render: (row) => <Numeric value={count(row.held_out)} />,
    },
    {
        header: "Test",
        description:
            "Rows with this label in the test set, which gives a second score; never trained on.",
        value: (row) => row.test,
        render: (row) => <Numeric value={count(row.test)} />,
    },
];

const SOURCE_COLUMNS: ColumnDef<Source, unknown>[] = [
    {
        header: "Table",
        meta: { description: "The source's table, as the dataset's query names it." },
        accessorKey: "table",
        cell: (info) => <Mono>{String(info.getValue())}</Mono>,
    },
    {
        header: "Source",
        meta: { description: "The source's name under Data." },
        accessorFn: (source) => source.name ?? NONE,
    },
    {
        header: "Kind",
        meta: {
            description:
                "What kind of source it is, such as an upload, a folder, a bucket or a database.",
        },
        accessorFn: (source) => source.kind ?? NONE,
    },
    {
        header: "Fingerprint",
        meta: {
            description:
                "What identified the source's contents when this dataset version was saved.",
        },
        accessorKey: "fingerprint",
        enableSorting: false,
        cell: (info) => <HashText>{String(info.getValue())}</HashText>,
    },
];

function CheckList({ checks }: { checks: Check[] }) {
    if (checks.length === 0) {
        return <Muted>No checks were recorded with this data.</Muted>;
    }
    return (
        <ul className="flex flex-col divide-y">
            {checks.map((check) => {
                const badge = CHECK_BADGES[check.status] ?? CHECK_BADGES.skipped;
                return (
                    <li
                        key={check.check}
                        className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2 first:pt-0 last:pb-0"
                    >
                        <span className="w-24 shrink-0">
                            <Badge variant={badge.variant}>{badge.label}</Badge>
                        </span>
                        <span className="min-w-0 flex-1">
                            <span className="font-semibold">{check.title}</span>
                            <span className="text-muted-foreground">{` · ${check.detail}`}</span>
                        </span>
                    </li>
                );
            })}
        </ul>
    );
}

function datasetVersion(data: Schemas["CardData"]): string {
    if (data.dataset_version === null || data.dataset_version === undefined) {
        return NONE;
    }
    const rows = data.dataset_version_feedback_rows ?? 0;
    return rows > 0
        ? `Version ${data.dataset_version}, plus ${count(rows)} ${rows === 1 ? "row" : "rows"} from feedback`
        : `Version ${data.dataset_version}`;
}

const DATA_TITLE = {
    anchor: "training-data",
    icon: IconDatabase,
    title: "Training data",
    description:
        "The dataset version this model version trained and scored on, with the checks run when it was saved.",
};

export function DataSection({ card }: { card: ModelCard }) {
    const data = card.training_data;
    if (!data) {
        return (
            <PanelSection {...DATA_TITLE}>
                <Muted>{NO_DATA}</Muted>
            </PanelSection>
        );
    }
    const splits = data.splits;
    const dataset = data.dataset_slug ? (
        <Link
            key="dataset"
            href={itemHref({ kind: "dataset", id: data.dataset_slug })}
            className="text-primary hover:underline"
        >
            {data.dataset_name ?? data.dataset_slug}
        </Link>
    ) : (
        NONE
    );
    return (
        <PanelSection {...DATA_TITLE} bare>
            <Panel>
                <Facts
                    items={[
                        ["Dataset", dataset],
                        ["Dataset version", datasetVersion(data)],
                        [
                            "SHA-256",
                            <Hash
                                key="dataset-version"
                                value={data.dataset_version_hash}
                                label="data hash"
                            />,
                        ],
                        ["Rows", <Numeric key="rows" value={count(data.dataset_version_rows)} />],
                        ["Saved", when(data.dataset_version_taken_at)],
                        [
                            "Splits",
                            <Numeric
                                key="splits"
                                value={`Train ${count(splits.train)} · held-out ${count(splits.held_out)} · test ${count(splits.test)} · few-shot ${count(splits.few_shot)}`}
                            />,
                        ],
                        [
                            "Personal data",
                            data.personal_data?.status === "warning" ? (
                                <span key="pii" className="text-warning">
                                    {data.personal_data.detail}
                                </span>
                            ) : (
                                (data.personal_data?.detail ?? "Not checked")
                            ),
                        ],
                    ]}
                />
            </Panel>
            <Subhead
                title="Label balance"
                caption={balanceCaption(data.label_balance?.length ?? 0)}
            />
            {data.label_balance ? (
                <EndsGrid
                    columns={BALANCE_COLUMNS}
                    rows={data.label_balance}
                    getRowId={(row) => row.label}
                    noun="labels"
                />
            ) : (
                <Muted>Not available: the data file could not be read.</Muted>
            )}
            <Subhead
                title="Sources"
                caption="Each source's fingerprint when the version was saved."
            />
            <DataGrid
                columns={SOURCE_COLUMNS}
                rows={data.sources}
                getRowId={(row) => row.table}
                empty="No source fingerprints were recorded with this data."
            />
            <Subhead title="Checks" />
            <Panel>
                <CheckList checks={data.checks} />
            </Panel>
        </PanelSection>
    );
}

function balanceCaption(labels: number): string {
    const base = "Usable rows per label in each split";
    return labels > FOLDED_LABELS
        ? `${base}: the 10 largest and the 10 smallest labels.`
        : `${base}.`;
}
