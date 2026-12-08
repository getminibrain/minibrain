import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
    Button,
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
    Label,
    RadioGroup,
    RadioGroupItem,
} from "obp-ui";
import { type ChangeEvent, type ReactNode, useRef, useState } from "react";
import {
    type NameTaken,
    type NameTakenInfo,
    type SourceAdded,
    type SourceSummary,
    api,
    unwrap,
    uploadFile,
} from "~/api/client";
import { keys, useDatasets, useSources } from "~/api/queries";
import { ErrorLine } from "~/components/Section";
import { DATA_FILE_TYPES } from "~/lib/dataFiles";
import { plural } from "~/lib/format";
import { fileSize } from "~/lib/time";
import type { SourceGroupId } from "./catalogue";
import { SourceIcon } from "./icons";
import { useDataRefresh } from "./parts";

export type AddKind = Exclude<SourceGroupId, "upload">;

export const SOURCE_CHOICES: { group: SourceGroupId; label: string; detail: string }[] = [
    { group: "upload", label: "Upload file", detail: "CSV, TSV, JSON, Parquet" },
    { group: "folder", label: "Folder on the server", detail: "Files read in place" },
    { group: "s3", label: "Object storage", detail: "S3, MinIO, Ceph" },
    { group: "database", label: "Database", detail: "PostgreSQL or MySQL table or query" },
    { group: "lakehouse", label: "Lakehouse table", detail: "Iceberg, Delta Lake" },
    { group: "https", label: "HTTPS JSON", detail: "Rows from a JSON API, read whole" },
    { group: "route", label: "Upstream route calls", detail: "A reference model's logged answers" },
];

export type SourceAdder = {
    choose: () => void;
    drop: (files: File[]) => void;
    addDemo: (file: string) => void;
    pending: "upload" | "demo" | null;
    error: unknown;
    picker: ReactNode;
    asking: ReactNode;
};

type Question = { file: File; taken: NameTakenInfo };

type Choice = Exclude<NameTaken, "fail">;

type NameTakenProps = {
    question: Question;
    pending: boolean;
    error: unknown;
    onCancel: () => void;
    onChoose: (choice: Choice) => void;
};

function NameTakenForm({
    question,
    pending,
    error,
    onCancel,
    onChoose,
    inline,
}: NameTakenProps & { inline: boolean }) {
    const sources = useSources();
    const datasets = useDatasets();
    const existing = (sources.data ?? []).find((source) => source.id === question.taken.taken);
    const replaceable = existing?.kind === "upload";
    const [picked, setPicked] = useState<Choice | null>(null);
    const choice: Choice = picked ?? (replaceable ? "replace" : "keep_both");
    const name = question.taken.name;
    const readers = (existing?.datasets ?? []).map(
        (slug) => datasets.data?.find((dataset) => dataset.slug === slug)?.name ?? slug,
    );
    const effect =
        readers.length === 0
            ? "No dataset reads it yet."
            : `${readers.join(", ")} can then save a new version from it.`;
    const title = replaceable
        ? `${name} is already uploaded`
        : `A source called ${name} already exists`;
    const description = `The new file (${fileSize(question.file.size)}) has different content.`;
    const buttons = (
        <>
            <Button type="button" variant="outline" onClick={onCancel}>
                Cancel
            </Button>
            <Button type="submit" loading={pending}>
                {choice === "replace" ? "Replace" : "Keep both"}
            </Button>
        </>
    );
    return (
        <form
            className={inline ? "flex flex-col gap-4" : "contents"}
            onSubmit={(event) => {
                event.preventDefault();
                onChoose(choice);
            }}
        >
            {inline ? (
                <div className="flex flex-col gap-1">
                    <p className="font-medium">{title}</p>
                    <p className="text-sm text-muted-foreground">{description}</p>
                </div>
            ) : (
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription>{description}</DialogDescription>
                </DialogHeader>
            )}
            <RadioGroup
                value={choice}
                onValueChange={(next) =>
                    setPicked(next === "replace" && replaceable ? "replace" : "keep_both")
                }
                aria-label="What to do with the new file"
                className="gap-3"
            >
                <Label className="flex items-start gap-2 font-normal">
                    <RadioGroupItem value="replace" disabled={!replaceable} className="mt-0.5" />
                    <span className="flex flex-col gap-0.5">
                        <span className="font-medium">Replace</span>
                        <span className="text-sm text-muted-foreground">
                            {replaceable ? (
                                <>
                                    {`${name} reads the new file. Table `}
                                    <span className="font-mono">{existing?.table}</span>
                                    {` stays, so SQL keeps working. ${effect}`}
                                </>
                            ) : (
                                `${name} is not an uploaded file, so a file cannot replace it.`
                            )}
                        </span>
                    </span>
                </Label>
                <Label className="flex items-start gap-2 font-normal">
                    <RadioGroupItem value="keep_both" className="mt-0.5" />
                    <span className="flex flex-col gap-0.5">
                        <span className="font-medium">Keep both</span>
                        <span className="text-sm text-muted-foreground">
                            {`Adds it as ${question.taken.suggestion}, a separate source.`}
                        </span>
                    </span>
                </Label>
            </RadioGroup>
            <ErrorLine error={error} />
            {inline ? (
                <div className="flex justify-end gap-2">{buttons}</div>
            ) : (
                <DialogFooter>{buttons}</DialogFooter>
            )}
        </form>
    );
}

function NameTakenDialog(props: Omit<NameTakenProps, "question"> & { question: Question | null }) {
    const { question, onCancel } = props;
    return (
        <Dialog open={question !== null} onOpenChange={(open) => !open && onCancel()}>
            <DialogContent className="sm:max-w-lg">
                {question && (
                    <NameTakenForm
                        key={question.taken.taken}
                        {...props}
                        question={question}
                        inline={false}
                    />
                )}
            </DialogContent>
        </Dialog>
    );
}

export function useSourceAdder(
    onAdded: (source: SourceAdded) => void,
    inline = false,
): SourceAdder {
    const refresh = useDataRefresh();
    const client = useQueryClient();
    const input = useRef<HTMLInputElement>(null);
    const [question, setQuestion] = useState<Question | null>(null);
    const added = async (source: SourceAdded) => {
        await refresh();
        const listed = client.getQueryData<SourceSummary[]>(keys.sources) ?? [];
        if (!listed.some((row) => row.id === source.id)) {
            await client.refetchQueries({ queryKey: keys.sources });
        }
        onAdded(source);
    };
    const upload = useMutation({
        mutationFn: ({ file, nameTaken }: { file: File; nameTaken: NameTaken }) =>
            uploadFile(file, nameTaken),
        onSuccess: async (result, { file }) => {
            if (result.outcome === "name_taken") {
                setQuestion({ file, taken: result.taken });
                return;
            }
            setQuestion(null);
            await added(result);
        },
    });
    const demo = useMutation({
        mutationFn: (file: string) =>
            unwrap(api.POST("/api/demo-data/{file}", { params: { path: { file } } })),
        onSuccess: added,
    });
    const send = (file: File | undefined) => {
        if (file && !upload.isPending) {
            upload.mutate({ file, nameTaken: "fail" });
        }
    };
    const choose = (event: ChangeEvent<HTMLInputElement>) => {
        send(event.target.files?.[0]);
        event.target.value = "";
    };
    const answer = {
        pending: upload.isPending,
        error: question ? upload.error : null,
        onCancel: () => {
            setQuestion(null);
            upload.reset();
        },
        onChoose: (choice: Choice) =>
            question && upload.mutate({ file: question.file, nameTaken: choice }),
    };
    return {
        choose: () => input.current?.click(),
        drop: (files) => send(files[0]),
        addDemo: (file) => demo.mutate(file),
        pending: upload.isPending ? "upload" : demo.isPending ? "demo" : null,
        error: (question ? null : upload.error) ?? demo.error,
        picker: (
            <>
                <input
                    ref={input}
                    type="file"
                    className="sr-only"
                    tabIndex={-1}
                    aria-label="Data file to upload"
                    accept={DATA_FILE_TYPES}
                    onChange={choose}
                    disabled={upload.isPending}
                />
                {!inline && <NameTakenDialog question={question} {...answer} />}
            </>
        ),
        asking:
            inline && question ? (
                <NameTakenForm key={question.taken.taken} question={question} inline {...answer} />
            ) : null,
    };
}

const ALREADY: Record<SourceSummary["kind"], string> = {
    upload: "This file is already uploaded",
    folder: "This folder is already added",
    s3: "This bucket path is already added",
    database: "This table is already added",
    iceberg: "This Iceberg table is already added",
    delta: "This Delta table is already added",
    route: "These calls are already added",
    https: "This URL is already added",
};

function alreadyText(source: SourceSummary): string {
    const what =
        source.kind === "database" && source.query
            ? "This query is already added"
            : ALREADY[source.kind];
    return `${what} as ${source.name}.`;
}

export function AlreadyAddedDialog({
    source,
    onOpenChange,
    onOpen,
}: {
    source: SourceSummary | null;
    onOpenChange: (open: boolean) => void;
    onOpen: (source: SourceSummary) => void;
}) {
    const upload = source?.kind === "upload";
    return (
        <Dialog open={source !== null} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <DialogHeader>
                    <DialogTitle>{upload ? "Already uploaded" : "Already added"}</DialogTitle>
                    <DialogDescription>
                        {source
                            ? `${alreadyText(source)} ${upload ? "Each file is stored once and is one source" : "Each location is one source"}, so every dataset that reads these rows reads the same table.`
                            : ""}
                    </DialogDescription>
                </DialogHeader>
                {source && (
                    <div className="flex items-center gap-3 rounded-lg border px-3 py-2.5">
                        <SourceIcon source={source} className="size-4 shrink-0" />
                        <span className="flex min-w-0 flex-1 flex-col">
                            <span className="truncate font-medium">{source.name}</span>
                            <span className="truncate text-sm text-muted-foreground tabular-nums">
                                {"Table "}
                                <span className="font-mono">{source.table}</span>
                                {source.rows === null ? "" : ` · ${plural(source.rows, "row")}`}
                                {source.datasets.length > 0
                                    ? ` · read by ${plural(source.datasets.length, "dataset")}`
                                    : ""}
                            </span>
                        </span>
                    </div>
                )}
                <DialogFooter>
                    <Button variant="outline" onClick={() => onOpenChange(false)}>
                        Cancel
                    </Button>
                    <Button
                        onClick={() => {
                            if (source) {
                                onOpen(source);
                            }
                            onOpenChange(false);
                        }}
                    >
                        {`Open ${source?.name ?? ""}`}
                    </Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function addSourceKind(adder: SourceAdder, onAdd: (kind: AddKind) => void) {
    return (group: SourceGroupId) => (group === "upload" ? adder.choose() : onAdd(group));
}
