import {
    IconChevronDown,
    IconDatabase,
    IconFileImport,
    IconMessage,
    IconPencil,
    IconPlus,
    IconTableImport,
} from "@tabler/icons-react";
import { useRouter } from "@tanstack/react-router";
import {
    Button,
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    InfoTip,
    Link,
} from "obp-ui";
import { type ReactNode, useState } from "react";
import type { ModelDetail, ModelRow, VersionInfo } from "~/api/client";
import { useTestExamples } from "~/api/feedbackQueries";
import { useGoldenSet } from "~/api/goldenQueries";
import { usePresets } from "~/api/queries";
import { FormRow, FormRows } from "~/components/FormRows";
import { FLUSH_GRID, PanelSection } from "~/components/Section";
import { TestExamples } from "~/components/TestExamples";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { playgroundHref } from "~/lib/modelLinks";
import { datasetHref } from "~/pages/data/catalogue";
import { AddExampleDialog } from "./addExample";
import { AnswerChecksRow } from "./answerChecks";
import { GoldenSetSummary, ImportExamplesDialog, PickExamplesDialog } from "./goldenSet";
import { scoredVersions } from "./scores";

function Muted({ children }: { children: ReactNode }) {
    return <span className="text-muted-foreground">{children}</span>;
}

function datasetLabel(detail: ModelDetail, number: number | null | undefined): string {
    const name = detail.dataset_name ?? detail.dataset ?? "Dataset";
    return number === null || number === undefined ? name : `${name} v${number}`;
}

function HeldOutRows({
    row,
    detail,
    versions,
    checked,
    builds,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
    checked: boolean;
    builds: boolean;
}) {
    const golden = useGoldenSet(row.key);
    const latest = scoredVersions(versions).at(-1);
    const current = detail?.dataset_version;
    const held = latest?.held_out?.examples ?? null;
    const newer =
        current && latest && current.number !== latest.dataset_version_number ? current : null;
    return (
        <FormRows>
            <FormRow
                label="Golden set"
                align="start"
                tip="The test examples below: every version is scored on them, and no version trains on them."
            >
                <GoldenSetSummary slug={row.key} golden={golden.data} builds={builds} />
            </FormRow>
            <FormRow label="Held-out rows">
                {latest && held !== null ? (
                    <span className="tabular-nums">
                        {`${count(held)} rows scored v${latest.number}${latest.golden_set ? `, ${count(latest.golden_set.examples)} of them golden` : ""}`}
                    </span>
                ) : (
                    <Muted>No version scored yet</Muted>
                )}
            </FormRow>
            <FormRow label="Dataset">
                {detail?.dataset ? (
                    <Link
                        href={datasetHref(detail.dataset)}
                        className="text-primary hover:underline"
                    >
                        {datasetLabel(detail, latest?.dataset_version_number ?? current?.number)}
                    </Link>
                ) : (
                    <Muted>None</Muted>
                )}
            </FormRow>
            {newer && detail && (
                <FormRow
                    label="Newer data"
                    tip="The next version is made from it and scored on its held-out rows."
                >
                    <span className="tabular-nums">
                        {`${datasetLabel(detail, newer.number)} · ${count(newer.counts.eval ?? 0)} held out`}
                    </span>
                </FormRow>
            )}
            {detail && <AnswerChecksRow slug={detail.slug} enabled={checked} />}
        </FormRows>
    );
}

function ExamplesBlock({ row }: { row: ModelRow }) {
    const examples = useTestExamples(row.key);
    const total = examples.data?.length ?? 0;
    return (
        <div id="test-examples" className="flex scroll-my-24 flex-col border-t">
            <div className="flex items-center gap-2 px-panel py-3">
                <h3 className="font-medium">Test examples</h3>
                <InfoTip label="About test examples" side="right">
                    The golden set: inputs with the answer they should get, checked by a person.
                    Write them, import a file, pick dataset rows or save them from the Playground.
                    Every version is scored on them, and no version trained after one joins trains
                    on it.
                </InfoTip>
                {total > 0 && (
                    <span className="text-sm text-muted-foreground tabular-nums">
                        {`${count(total)} in the golden set`}
                    </span>
                )}
            </div>
            <div className={FLUSH_GRID}>
                <TestExamples slug={row.key} />
            </div>
        </div>
    );
}

type Adding = "write" | "import" | "pick" | null;

function AddExamplesMenu({
    row,
    detail,
    onAdd,
}: {
    row: ModelRow;
    detail: ModelDetail;
    onAdd: (adding: Adding) => void;
}) {
    const router = useRouter();
    const data = Boolean(detail.dataset_version);
    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <Button variant="outline">
                    <IconPlus aria-hidden="true" />
                    Add test examples
                    <IconChevronDown aria-hidden="true" />
                </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-64">
                <DropdownMenuItem onSelect={() => onAdd("write")}>
                    <IconPencil />
                    Write one…
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => onAdd("import")}>
                    <IconFileImport />
                    Import a file…
                </DropdownMenuItem>
                <DropdownMenuItem
                    disabled={!data}
                    className={data ? undefined : "items-start"}
                    onSelect={() => onAdd("pick")}
                >
                    <IconTableImport className={data ? undefined : "mt-0.5"} />
                    <span className="flex flex-col">
                        <span>Pick from the dataset…</span>
                        {!data && (
                            <span className="text-sm whitespace-normal text-muted-foreground">
                                This model has no data yet.
                            </span>
                        )}
                    </span>
                </DropdownMenuItem>
                <DropdownMenuItem onSelect={() => router.history.push(playgroundHref(row.key))}>
                    <IconMessage />
                    Save from the Playground
                </DropdownMenuItem>
            </DropdownMenuContent>
        </DropdownMenu>
    );
}

export function TestedOnPanel({
    row,
    detail,
    versions,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
}) {
    const can = useCan();
    const presets = usePresets();
    const [adding, setAdding] = useState<Adding>(null);
    const builds = can.build && detail !== undefined;
    const preset = presets.data?.presets.find((item) => item.key === detail?.preset);
    const checked = builds && (preset?.checks.length ?? 0) > 0;
    return (
        <PanelSection
            icon={IconDatabase}
            anchor="tested-on"
            title="What it's tested on"
            tip="No version trains on the golden set or the held-out rows. Held-out rows are set aside when a dataset version is made, so every version made from it is scored on the same rows; the golden set joins them for every version."
            actions={
                builds && detail && <AddExamplesMenu row={row} detail={detail} onAdd={setAdding} />
            }
            flush
        >
            <div className="p-panel">
                <HeldOutRows
                    row={row}
                    detail={detail}
                    versions={versions}
                    checked={checked}
                    builds={builds}
                />
            </div>
            {builds && <ExamplesBlock row={row} />}
            {builds && detail && (
                <>
                    <AddExampleDialog
                        detail={detail}
                        open={adding === "write"}
                        onOpenChange={(open) => setAdding(open ? "write" : null)}
                    />
                    <ImportExamplesDialog
                        detail={detail}
                        open={adding === "import"}
                        onOpenChange={(open) => setAdding(open ? "import" : null)}
                    />
                    <PickExamplesDialog
                        detail={detail}
                        open={adding === "pick"}
                        onOpenChange={(open) => setAdding(open ? "pick" : null)}
                    />
                </>
            )}
        </PanelSection>
    );
}
