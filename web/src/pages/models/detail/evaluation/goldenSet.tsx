import { IconRefresh } from "@tabler/icons-react";
import type { ColumnDef } from "@tanstack/react-table";
import {
    Button,
    DataGrid,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    DropZone,
    SearchInput,
    Textarea,
    useToast,
} from "obp-ui";
import { type FormEvent, useState } from "react";
import type { ModelDetail } from "~/api/client";
import {
    CANDIDATE_PAGE,
    type CandidateRow,
    type GoldenSetInfo,
    type ImportResult,
    useGoldenCandidates,
    useImportExamples,
    usePickExamples,
    useScoreGoldenSet,
} from "~/api/goldenQueries";
import { FormControl, FormRow, FormRows } from "~/components/FormRows";
import { ErrorLine, errorMessage } from "~/components/Section";
import { SkeletonText } from "~/components/Skeletons";
import { count } from "~/lib/format";

const ACCEPTED = ".jsonl,.json,.csv,.tsv,.txt";
const SAMPLE = '{"input": "I was charged twice this month", "expected": "billing"}';

function versionList(numbers: number[]): string {
    const shown = [...numbers].sort((left, right) => left - right).map((number) => `v${number}`);
    if (shown.length <= 1) {
        return shown.join("");
    }
    return `${shown.slice(0, -1).join(", ")} and ${shown.at(-1)}`;
}

function examplesText(total: number): string {
    return total === 1 ? "1 example" : `${count(total)} examples`;
}

function resultText(result: ImportResult): string {
    const parts = [`${count(result.added)} added`];
    if (result.duplicates > 0) {
        parts.push(`${count(result.duplicates)} already in the golden set`);
    }
    if (result.skipped > 0) {
        parts.push(`${count(result.skipped)} skipped`);
    }
    return parts.join(" · ");
}

export function GoldenSetSummary({
    slug,
    golden,
    builds,
}: {
    slug: string;
    golden: GoldenSetInfo | undefined;
    builds: boolean;
}) {
    const toast = useToast();
    const score = useScoreGoldenSet(slug);
    if (!golden) {
        return <SkeletonText label="Loading the golden set" lines={1} className="w-32" />;
    }
    const run = () =>
        score.mutate(undefined, {
            onSuccess: (started) =>
                toast({
                    title:
                        started.versions.length > 0
                            ? `Scoring ${versionList(started.versions)} on the golden set`
                            : "Nothing to score",
                    tone: "success",
                }),
            onError: (error) =>
                toast({
                    title: "Not started",
                    description: errorMessage(error),
                    tone: "destructive",
                }),
        });
    return (
        <span className="flex flex-col gap-2">
            <span className="tabular-nums">
                {golden.examples === 0 ? (
                    <span className="text-muted-foreground">
                        No test examples yet: every version is scored on the ones you add
                    </span>
                ) : (
                    `${examplesText(golden.examples)}, held out of every version and never trained on`
                )}
                {golden.latest && (
                    <span className="text-muted-foreground">{` · golden set version ${golden.latest.number}`}</span>
                )}
            </span>
            {golden.scoring.length > 0 && (
                <span className="text-sm text-muted-foreground">
                    {`Scoring ${versionList(golden.scoring)} on today's golden set`}
                </span>
            )}
            {golden.stale.length > 0 && (
                <span className="flex flex-wrap items-center gap-3">
                    <span className="text-sm text-warning">
                        {`${versionList(golden.stale)} ${golden.stale.length === 1 ? "was" : "were"} scored on another golden set, so scores are not comparable yet`}
                    </span>
                    {builds && (
                        <Button
                            variant="outline"
                            size="sm"
                            disabled={score.isPending}
                            onClick={run}
                        >
                            <IconRefresh aria-hidden="true" />
                            {`Score ${golden.stale.length === 1 ? "it" : "them"} again`}
                        </Button>
                    )}
                </span>
            )}
        </span>
    );
}

export function ImportExamplesDialog({
    detail,
    open,
    onOpenChange,
}: {
    detail: ModelDetail;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const toast = useToast();
    const add = useImportExamples(detail.slug);
    const [content, setContent] = useState("");
    const [file, setFile] = useState<string | null>(null);
    const close = () => {
        onOpenChange(false);
        setContent("");
        setFile(null);
        add.reset();
    };
    const read = (files: File[]) => {
        const chosen = files[0];
        if (!chosen) {
            return;
        }
        chosen.text().then((text) => {
            setContent(text);
            setFile(chosen.name);
        });
    };
    const submit = (event: FormEvent) => {
        event.preventDefault();
        add.mutate(content, {
            onSuccess: (result) => {
                if (result.problems.length === 0) {
                    close();
                }
                toast({
                    title: result.added > 0 ? "Golden set updated" : "Nothing added",
                    description: resultText(result),
                    tone: result.added > 0 ? "success" : "warning",
                });
            },
        });
    };
    const problems = add.data?.problems ?? [];
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-2xl">
                <form noValidate onSubmit={submit} className="flex flex-col gap-6">
                    <DialogHeader>
                        <DialogTitle>Import test examples</DialogTitle>
                        <DialogDescription>
                            {`Paste or choose JSON Lines, JSON, CSV or TSV: an input (or messages) and the answer ${detail.name} should give, as expected, answer or label.`}
                        </DialogDescription>
                    </DialogHeader>
                    <FormRows labels="compact">
                        <FormRow id="golden-import" label="Examples" align="start">
                            <FormControl width="full">
                                <DropZone
                                    accept={ACCEPTED}
                                    onFiles={read}
                                    title={file ?? "Drop a file here"}
                                    description="JSON Lines, JSON, CSV or TSV"
                                />
                                <Textarea
                                    id="golden-import"
                                    rows={8}
                                    value={content}
                                    placeholder={SAMPLE}
                                    onChange={(event) => {
                                        setContent(event.target.value);
                                        setFile(null);
                                    }}
                                    className="font-mono"
                                />
                            </FormControl>
                        </FormRow>
                    </FormRows>
                    {problems.length > 0 && (
                        <div className="flex flex-col gap-1 text-sm">
                            <span className="text-warning">{`${resultText(add.data as ImportResult)}:`}</span>
                            {problems.map((problem) => (
                                <span key={problem} className="text-muted-foreground">
                                    {problem}
                                </span>
                            ))}
                        </div>
                    )}
                    <ErrorLine error={add.error} />
                    <DialogFooter>
                        <Button type="button" variant="outline" onClick={close}>
                            {problems.length > 0 ? "Close" : "Cancel"}
                        </Button>
                        <Button type="submit" disabled={add.isPending || !content.trim()}>
                            Import
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

const CANDIDATE_COLUMNS: ColumnDef<CandidateRow, unknown>[] = [
    {
        id: "input",
        header: "Input",
        meta: { description: "The row's input, as the dataset version holds it." },
        accessorFn: (row) => row.input,
        cell: ({ row }) => (
            <span className="line-clamp-2 min-w-72 whitespace-normal">{row.original.input}</span>
        ),
    },
    {
        id: "expected",
        header: "Expected answer",
        meta: { description: "The answer the row expects, which the test example keeps." },
        accessorFn: (row) => row.expected,
        cell: ({ row }) => (
            <span className="line-clamp-2 max-w-64 whitespace-normal">{row.original.expected}</span>
        ),
    },
    {
        id: "golden",
        header: "Golden set",
        meta: { description: "Whether the row is already one of the golden set's test examples." },
        accessorFn: (row) => row.in_golden_set,
        cell: ({ row }) =>
            row.original.in_golden_set ? (
                <span className="text-muted-foreground">Already in it</span>
            ) : null,
    },
];

export function PickExamplesDialog({
    detail,
    open,
    onOpenChange,
}: {
    detail: ModelDetail;
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const toast = useToast();
    const [q, setQ] = useState("");
    const [offset, setOffset] = useState(0);
    const [picked, setPicked] = useState<string[]>([]);
    const page = useGoldenCandidates(detail.slug, q, offset, open);
    const pick = usePickExamples(detail.slug);
    const close = () => {
        onOpenChange(false);
        setQ("");
        setOffset(0);
        setPicked([]);
        pick.reset();
    };
    const found = page.data;
    const total = found?.total ?? 0;
    const submit = () => {
        if (!found?.dataset_version_id) {
            return;
        }
        pick.mutate(
            { dataset_version_id: found.dataset_version_id, rows: picked.map(Number) },
            {
                onSuccess: (result) => {
                    close();
                    toast({
                        title: "Golden set updated",
                        description: resultText(result),
                        tone: "success",
                    });
                },
            },
        );
    };
    const version = found?.dataset_version_number;
    return (
        <Dialog open={open} onOpenChange={(next) => !next && close()}>
            <DialogContent className="sm:max-w-4xl">
                <DialogHeader>
                    <DialogTitle>Pick test examples from the dataset</DialogTitle>
                    <DialogDescription>
                        {`Rows of ${detail.dataset_name ?? "the dataset"}${version ? ` v${version}` : ""}. Picked rows join the golden set, and versions trained from now on leave them out of their training data.`}
                    </DialogDescription>
                </DialogHeader>
                <SearchInput
                    value={q}
                    onValueChange={(next) => {
                        setQ(next);
                        setOffset(0);
                    }}
                    placeholder="Search inputs and answers"
                    aria-label="Search rows"
                    className="max-w-sm"
                />
                <DataGrid
                    columns={CANDIDATE_COLUMNS}
                    rows={(found?.rows ?? []).filter(
                        (row) => !row.in_golden_set || picked.includes(String(row.row)),
                    )}
                    getRowId={(row) => String(row.row)}
                    rowLabel={(row) => row.input}
                    selectedIds={picked}
                    onSelectedIdsChange={setPicked}
                    loading={page.isLoading}
                    loadingLabel="Loading the golden set"
                    maxHeight="24rem"
                    sortable={false}
                    empty={
                        found && !found.dataset_version_id
                            ? "This model has no dataset yet."
                            : "No rows match."
                    }
                />
                <div className="flex items-center justify-between gap-4 text-sm text-muted-foreground tabular-nums">
                    <span>
                        {total > 0
                            ? `Rows ${count(offset + 1)}–${count(Math.min(offset + CANDIDATE_PAGE, total))} of ${count(total)}`
                            : null}
                    </span>
                    <span className="flex gap-2">
                        <Button
                            variant="outline"
                            size="sm"
                            disabled={offset === 0}
                            onClick={() => setOffset(Math.max(0, offset - CANDIDATE_PAGE))}
                        >
                            Previous
                        </Button>
                        <Button
                            variant="outline"
                            size="sm"
                            disabled={offset + CANDIDATE_PAGE >= total}
                            onClick={() => setOffset(offset + CANDIDATE_PAGE)}
                        >
                            Next
                        </Button>
                    </span>
                </div>
                <ErrorLine error={pick.error ?? page.error} />
                <DialogFooter>
                    <Button type="button" variant="outline" onClick={close}>
                        Cancel
                    </Button>
                    <Button disabled={picked.length === 0 || pick.isPending} onClick={submit}>
                        {picked.length === 1 ? "Add 1 row" : `Add ${count(picked.length)} rows`}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}
