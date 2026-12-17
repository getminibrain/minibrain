import { IconSchool } from "@tabler/icons-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Button,
    DataGrid,
    Field,
    Link,
    PickDialog,
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
    SqlEditor,
} from "obp-ui";
import { ChatBubble } from "obp-ui/chat";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import {
    type ExampleInfo,
    type MappingInfo,
    type ModelDetail,
    type PreviewResponse,
    type QueryResponse,
    api,
    unwrap,
} from "~/api/client";
import { keys, useDatasets, useGolden, useModel, useModels, usePreview } from "~/api/queries";
import { useDatasetOptions } from "~/components/DatasetOptions";
import { NotFoundState, QueryError } from "~/components/ErrorState";
import { PageHeader } from "~/components/PageHeader";
import { ErrorLine, Page, Section, Stat } from "~/components/Section";
import { SkeletonCards } from "~/components/Skeletons";
import { asCode, count, dateTime } from "~/lib/format";
import { useSearchParam } from "~/lib/listSearch";
import { modelPageHref, trainHref } from "~/lib/modelLinks";
import { modelsHref } from "~/lib/modelsSearch";
import { sqlProblem } from "~/lib/sqlError";
import { DataExplorer } from "./data/Explorer";
import { SampleNote, SampleOffer, type SampleRequest, useOverLimit } from "./data/SampleOffer";
import { itemHref, newDatasetHref } from "./data/catalogue";
import { naturalSort, resultColumns } from "./data/resultColumns";

type Row = { input: string | null; label: string | null };

const ROW_COLUMNS: ColumnDef<Row, unknown>[] = [
    {
        header: "Input",
        meta: {
            description: "The text from the column mapped as the input, as the model will see it.",
        },
        accessorKey: "input",
        enableSorting: false,
        cell: (info) => <Clamp text={info.getValue()} />,
    },
    {
        header: "Label",
        id: "label",
        meta: { description: "The answer from the column mapped as the label." },
        accessorFn: (row) => row.label ?? undefined,
        sortingFn: naturalSort(),
        sortUndefined: "last",
        cell: (info) => <span className="font-mono">{String(info.getValue() ?? "–")}</span>,
    },
];

function Clamp({ text }: { text: unknown }) {
    return <span className="line-clamp-2 max-w-xl">{text === null ? "–" : String(text)}</span>;
}

function useRefresh(slug: string) {
    const queryClient = useQueryClient();
    return useCallback(
        async (detail?: ModelDetail) => {
            if (detail) {
                queryClient.setQueryData(keys.model(slug), detail);
            }
            await queryClient.invalidateQueries({ queryKey: ["model", slug] });
            await queryClient.invalidateQueries({ queryKey: keys.models });
        },
        [queryClient, slug],
    );
}

function SourceSection({ detail }: { detail: ModelDetail }) {
    const source = detail.source;
    return (
        <Section
            title="Source"
            caption="A CSV, TSV, JSON, JSON Lines or Parquet file. It is copied into this install."
            actions={
                <Button asChild variant={source ? "outline" : "default"} size="sm">
                    <Link href="/data">{source ? "Change data" : "Add data"}</Link>
                </Button>
            }
        >
            {source ? (
                <div className="flex flex-col gap-3">
                    <div className="flex flex-wrap gap-6">
                        <Stat
                            label="File"
                            value={<span className="font-mono">{source.file}</span>}
                        />
                        <Stat label="Rows" value={count(source.rows)} />
                        <Stat label="Columns" value={count(source.columns.length)} />
                    </div>
                    <p className="text-muted-foreground">
                        {source.columns.map((column) => (
                            <span key={column.name} className="mr-3 inline-block">
                                <span className="font-mono text-foreground">{column.name}</span>{" "}
                                {column.type.toLowerCase()}
                            </span>
                        ))}
                    </p>
                </div>
            ) : (
                <p className="text-muted-foreground">No data yet.</p>
            )}
        </Section>
    );
}

function ColumnSelect({
    id,
    label,
    value,
    columns,
    onChange,
}: {
    id: string;
    label: string;
    value: string;
    columns: string[];
    onChange: (value: string) => void;
}) {
    return (
        <Field id={id} label={label}>
            <Select value={value} onValueChange={(next) => onChange(String(next ?? ""))}>
                <SelectTrigger id={id} className="w-56">
                    <SelectValue placeholder="Pick a column" />
                </SelectTrigger>
                <SelectContent>
                    {columns.map((column) => (
                        <SelectItem key={column} value={column}>
                            {column}
                        </SelectItem>
                    ))}
                </SelectContent>
            </Select>
        </Field>
    );
}

type MappingBody = { input_column?: string; label_column?: string; sql?: string };

function MappingSection({
    columns,
    mapping,
    onSave,
    onRun,
    title = "Mapping",
    saveLabel,
    before,
    extraActions,
}: {
    columns: string[];
    mapping: MappingInfo;
    onSave: (body: MappingBody) => Promise<unknown>;
    onRun: (sql: string) => Promise<QueryResponse>;
    title?: string;
    saveLabel?: string;
    before?: ReactNode;
    extraActions?: ReactNode;
}) {
    const [input, setInput] = useState(mapping.input_column ?? "");
    const [label, setLabel] = useState(mapping.label_column ?? "");
    const [sql, setSql] = useState(mapping.sql ?? "");
    const [editing, setEditing] = useState(false);
    useEffect(() => {
        setInput(mapping.input_column ?? "");
        setLabel(mapping.label_column ?? "");
        setSql(mapping.sql ?? "");
    }, [mapping]);
    const save = useMutation({ mutationFn: onSave });
    const run = useMutation({ mutationFn: onRun });
    const problem = run.error
        ? sqlProblem(run.error, run.variables, sql)
        : sqlProblem(save.error, save.variables?.sql, sql);
    const runSql = (text: string) => {
        if (text.trim() && !run.isPending) {
            run.mutate(text);
        }
    };
    return (
        <Section
            title={title}
            caption="Pick the column the model reads and the column it should answer with, or write SQL over the table source."
            actions={
                <>
                    <Button variant="ghost" size="sm" onClick={() => setEditing(!editing)}>
                        {editing ? "Use columns" : "Edit SQL"}
                    </Button>
                    {extraActions}
                </>
            }
        >
            {before}
            {editing ? (
                <div className="flex flex-col gap-2">
                    <SqlEditor
                        value={sql}
                        onValueChange={setSql}
                        onRun={runSql}
                        schema={{ source: columns }}
                        diagnostics={problem?.diagnostics}
                        minLines={6}
                        aria-label="SQL"
                    />
                    <p className="text-sm text-muted-foreground">
                        Return two columns named <span className="font-mono">input</span> and{" "}
                        <span className="font-mono">label</span>; Cmd/Ctrl+Enter runs it. Queries
                        are read-only and cannot reach files or the network.
                    </p>
                    <div className="flex gap-2">
                        <Button variant="outline" size="sm" onClick={() => runSql(sql)}>
                            Run
                        </Button>
                        <Button size="sm" onClick={() => save.mutate({ sql })}>
                            {saveLabel ?? "Save SQL"}
                        </Button>
                    </div>
                    <ErrorLine error={problem?.message} />
                    {run.data && (
                        <DataGrid columns={resultColumns(run.data)} rows={run.data.rows} />
                    )}
                </div>
            ) : (
                <div className="flex flex-col gap-2">
                    <div className="flex flex-wrap items-end gap-3">
                        <ColumnSelect
                            id="input-column"
                            label="Input"
                            value={input}
                            columns={columns}
                            onChange={setInput}
                        />
                        <ColumnSelect
                            id="label-column"
                            label="Label"
                            value={label}
                            columns={columns}
                            onChange={setLabel}
                        />
                        <Button
                            size="default"
                            disabled={!input || !label}
                            loading={save.isPending}
                            onClick={() =>
                                save.mutate({ input_column: input, label_column: label })
                            }
                        >
                            {saveLabel ?? "Save mapping"}
                        </Button>
                    </div>
                    <ErrorLine error={save.error} />
                </div>
            )}
        </Section>
    );
}

function PreviewSection({ data, error }: { data: PreviewResponse | undefined; error: unknown }) {
    const quality = data?.quality;
    return (
        <Section
            title="Preview"
            caption="The first rows as the model will see them, and checks over all rows."
        >
            <ErrorLine error={error} />
            {quality && (
                <div className="mb-4 flex flex-wrap gap-6">
                    <Stat label="Rows" value={count(quality.rows)} />
                    <Stat label="Empty" value={count(quality.empty)} />
                    <Stat label="Duplicate inputs" value={count(quality.duplicates)} />
                    <Stat label="Labels" value={count(quality.labels)} />
                    <Stat
                        label="Rows per label"
                        value={`${count(quality.smallest_label)}–${count(quality.largest_label)}`}
                    />
                    <Stat
                        label="Average input"
                        value={`${count(quality.mean_input_chars)} chars`}
                    />
                </div>
            )}
            {data && (
                <div className="flex flex-col gap-4">
                    <DataGrid columns={ROW_COLUMNS} rows={data.rows} />
                    <div className="flex max-w-2xl flex-col gap-2">
                        <h3 className="font-semibold">One training example</h3>
                        {data.example.map((message) => (
                            <ChatBubble
                                key={message.role}
                                role={message.role === "user" ? "user" : "system"}
                                text={message.content}
                            />
                        ))}
                        <ChatBubble
                            role="assistant"
                            text={asCode(data.rows.find((row) => row.label)?.label ?? "")}
                        />
                    </div>
                </div>
            )}
        </Section>
    );
}

const GOLDEN_COLUMNS: ColumnDef<ExampleInfo, unknown>[] = [
    {
        header: "Input",
        meta: { description: "A test set row's input; no version trains on the test set." },
        accessorKey: "input",
        enableSorting: false,
        cell: (info) => <Clamp text={info.getValue()} />,
    },
    {
        header: "Label",
        meta: { description: "The label the test set row expects." },
        accessorKey: "expected",
        sortingFn: naturalSort(),
        cell: (info) => <span className="font-mono">{String(info.getValue())}</span>,
    },
];

function DatasetSection({ detail }: { detail: ModelDetail }) {
    const refresh = useRefresh(detail.slug);
    const build = useMutation({
        mutationFn: (sample?: SampleRequest) =>
            unwrap(
                api.POST("/api/models/{name}/dataset-versions", {
                    params: { path: { name: detail.slug } },
                    body: sample ? { sample } : null,
                }),
            ),
        onSuccess: () => refresh(),
    });
    const over = useOverLimit(build.error, build.isPending && Boolean(build.variables));
    const golden = useGolden(detail.slug, Boolean(detail.dataset_version));
    const [showGolden, setShowGolden] = useState(false);
    if (!detail.mapping.sql) {
        return null;
    }
    const datasetVersion = detail.dataset_version;
    return (
        <Section
            title="Dataset version"
            caption="The saved copy of the dataset's rows that new versions train on, split into a test set, a held-out set, few-shot examples and training rows."
            actions={
                <Button size="sm" onClick={() => build.mutate(undefined)} loading={build.isPending}>
                    {datasetVersion ? "Update" : "Save version 1"}
                </Button>
            }
        >
            {over ? (
                <SampleOffer
                    total={over.total_rows}
                    limit={over.row_limit}
                    seed={datasetVersion?.sample?.seed}
                    pending={build.isPending}
                    onTake={(sample) => build.mutate(sample)}
                />
            ) : (
                <ErrorLine error={build.error} />
            )}
            {datasetVersion ? (
                <div className="flex flex-col gap-3">
                    <div className="flex flex-wrap gap-6">
                        <Stat label="Test set" value={count(datasetVersion.counts.golden)} />
                        <Stat label="Held-out" value={count(datasetVersion.counts.eval)} />
                        <Stat label="Few-shot" value={count(datasetVersion.counts.shots)} />
                        <Stat label="Training" value={count(datasetVersion.counts.train)} />
                        <Stat label="Labels" value={count(datasetVersion.labels.length)} />
                        <Stat
                            label="Version"
                            value={
                                datasetVersion.number == null ? "–" : count(datasetVersion.number)
                            }
                        />
                        <Stat
                            label="SHA-256"
                            value={
                                <span className="font-mono">
                                    {datasetVersion.hash.slice(0, 12)}
                                </span>
                            }
                        />
                    </div>
                    <SampleNote sample={datasetVersion.sample} />
                    <p className="text-sm text-muted-foreground">
                        Saved {dateTime(datasetVersion.taken_at ?? datasetVersion.created_at)}
                    </p>
                    <div>
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setShowGolden(!showGolden)}
                        >
                            {showGolden ? "Hide test set" : "Show test set"}
                        </Button>
                    </div>
                    {showGolden && <DataGrid columns={GOLDEN_COLUMNS} rows={golden.data ?? []} />}
                </div>
            ) : (
                <p className="text-muted-foreground">
                    Save a version of the dataset before scoring or training.
                </p>
            )}
        </Section>
    );
}

function DatasetPicker({ detail }: { detail: ModelDetail }) {
    const refresh = useRefresh(detail.slug);
    const datasets = useDatasets();
    const choose = useMutation({
        mutationFn: (dataset: string) =>
            unwrap(
                api.PUT("/api/models/{name}/dataset", {
                    params: { path: { name: detail.slug } },
                    body: { dataset },
                }),
            ),
        onSuccess: refresh,
    });
    const datasetList = datasets.data ?? [];
    const options = useDatasetOptions(datasetList, (dataset) => ({
        meta: `${count(dataset.rows)} rows`,
    }));
    return (
        <Section
            title="Dataset"
            caption="Datasets are shared: several models can train on the same one. Pick one, or create a new dataset from your files."
            actions={
                <Link href="/data" className="text-primary hover:underline">
                    All datasets
                </Link>
            }
        >
            <div className="flex flex-wrap items-center gap-3">
                <div className="w-72">
                    <PickDialog
                        id="model-dataset"
                        title="Choose a dataset"
                        ariaLabel="Dataset"
                        value={detail.dataset ?? null}
                        onChange={(next) => choose.mutate(next)}
                        disabled={
                            datasetList.length === 0 ||
                            choose.isPending ||
                            Boolean(detail.dataset_lock)
                        }
                        placeholder={datasetList.length ? "Pick a dataset" : "No datasets yet"}
                        empty="No dataset matches."
                        options={options}
                    />
                </div>
                {detail.dataset ? (
                    <Link
                        href={itemHref({ kind: "dataset", id: detail.dataset })}
                        className="text-primary hover:underline"
                    >
                        Open dataset
                    </Link>
                ) : (
                    <Link href={newDatasetHref()} className="text-primary hover:underline">
                        New dataset
                    </Link>
                )}
            </div>
            {detail.dataset_lock && (
                <p className="text-sm text-muted-foreground">{detail.dataset_lock}</p>
            )}
            <ErrorLine error={choose.error} />
        </Section>
    );
}

function DataSections({ slug }: { slug: string }) {
    const { data } = useModel(slug);
    const refresh = useRefresh(slug);
    const mapped = Boolean(data?.mapping.sql);
    const preview = usePreview(slug, mapped);
    if (!data) {
        return (
            <SkeletonCards label="Loading the model's data" count={2} lines={3} className="gap-4" />
        );
    }
    const path = { params: { path: { name: slug } } };
    return (
        <>
            <DatasetPicker detail={data} />
            <SourceSection detail={data} />
            {data.source && (
                <MappingSection
                    columns={data.source.columns.map((column) => column.name)}
                    mapping={data.mapping}
                    onSave={(body) =>
                        unwrap(api.PUT("/api/models/{name}/mapping", { ...path, body })).then(
                            refresh,
                        )
                    }
                    onRun={(sql) =>
                        unwrap(api.POST("/api/models/{name}/query", { ...path, body: { sql } }))
                    }
                />
            )}
            {mapped && <PreviewSection data={preview.data} error={preview.error} />}
            <DatasetSection detail={data} />
        </>
    );
}

function TrainAction({ slug }: { slug: string }) {
    const detail = useModel(slug).data;
    if (!detail?.dataset_version || detail.dataset_version.too_few_rows) {
        return null;
    }
    return (
        <Button asChild>
            <Link href={trainHref(slug)}>
                <IconSchool />
                Train
            </Link>
        </Button>
    );
}

function ModelData({ slug }: { slug: string }) {
    const models = useModels();
    const model = models.data?.find((item) => item.key === slug);
    return (
        <Page>
            <PageHeader
                title="Data"
                crumbs={
                    model
                        ? [
                              { label: "Models", href: modelsHref() },
                              { label: model.name, href: modelPageHref(slug) },
                              { label: "Data" },
                          ]
                        : undefined
                }
                caption={`The dataset ${model?.name ?? "this model"} trains on, its mapping and its latest version.`}
                actions={model && <TrainAction slug={slug} />}
            />
            {models.error && !models.data && (
                <QueryError heading="h2" error={models.error} retry={models.refetch} />
            )}
            {models.data && !model && (
                <NotFoundState
                    heading="h2"
                    title="Model not found"
                    primary={{ label: "Go to Data", href: "/data" }}
                    secondary={{ label: "Go to Models", href: modelsHref() }}
                >
                    {"No custom model is called "}
                    <code className="font-mono text-foreground">{slug}</code>
                    {". It may have been deleted or renamed."}
                </NotFoundState>
            )}
            {model && <DataSections key={slug} slug={slug} />}
        </Page>
    );
}

export function DataPage() {
    const requested = useSearchParam("model");
    return requested ? <ModelData slug={requested} /> : <DataExplorer />;
}
