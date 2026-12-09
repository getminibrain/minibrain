import { IconListCheck, IconScale } from "@tabler/icons-react";
import { Link } from "obp-ui";
import { type ReactNode, useState } from "react";
import type { ModelDetail, ModelRow, PromotionInfo, VersionInfo } from "~/api/client";
import { useTestExamples } from "~/api/feedbackQueries";
import { useGoldenSet } from "~/api/goldenQueries";
import { usePresets } from "~/api/queries";
import { FLUSH_GRID, PanelSection } from "~/components/Section";
import { TestExamples } from "~/components/TestExamples";
import { useCan } from "~/lib/access";
import { count } from "~/lib/format";
import { contractSentence, targetPercent } from "~/lib/judging";
import { metricName } from "~/lib/metrics";
import { datasetHref } from "~/pages/data/catalogue";
import { EditButton } from "../aboutEdit";
import { Clipped, Group, GroupColumns, Muted, Row } from "../facts";
import { AnswerChecksGroup } from "./answerChecks";
import { GoldenSetSummary } from "./goldenSet";
import { scoredVersions } from "./scores";
import {
    AnswersDialog,
    GradersDialog,
    JUDGE,
    RubricDialog,
    RuleDialog,
    judgeShown,
    mainMetricOf,
    useGraderOptions,
    useJudgeName,
} from "./scoring";
import { AddExamplesMenu, type Adding, ExampleDialogs } from "./testedOn";

type Editing = "answers" | "graders" | "rubric" | "rule" | null;

const SIGNS: Record<string, string> = { ">=": "≥", "<=": "≤", "==": "=", ">": ">", "<": "<" };

function datasetLabel(detail: ModelDetail, number: number | null | undefined): string {
    const name = detail.dataset_name ?? detail.dataset ?? "Dataset";
    return number === null || number === undefined ? name : `${name} v${number}`;
}

function thresholdText(rule: PromotionInfo): string | null {
    const parts = (rule.thresholds ?? []).map(
        (item) =>
            `${metricName(item.metric)} ${SIGNS[item.op] ?? item.op} ${item.value <= 1 ? `${Math.round(item.value * 100)}%` : item.value}`,
    );
    return parts.length > 0 ? parts.join(", ") : null;
}

function TestedOn({
    row,
    detail,
    versions,
    builds,
}: {
    row: ModelRow;
    detail: ModelDetail | undefined;
    versions: VersionInfo[];
    builds: boolean;
}) {
    const golden = useGoldenSet(row.key);
    const latest = scoredVersions(versions).at(-1);
    const current = detail?.dataset_version;
    const held = latest?.held_out?.examples ?? null;
    const newer =
        current && latest && current.number !== latest.dataset_version_number ? current : null;
    return (
        <Group title="Tested on" caption="Never trained on">
            <Row label="Held-out rows">
                {latest && held !== null ? (
                    <Clipped
                        text={`${count(held)} rows · scored v${latest.number}${latest.golden_set ? ` · ${count(latest.golden_set.examples)} golden` : ""}`}
                    />
                ) : (
                    <Muted>No version scored yet</Muted>
                )}
            </Row>
            <Row label="Golden set">
                <GoldenSetSummary slug={row.key} golden={golden.data} builds={builds} />
            </Row>
            <Row label="Dataset">
                {detail?.dataset ? (
                    <Link
                        href={datasetHref(detail.dataset)}
                        className="truncate text-primary hover:underline"
                    >
                        {datasetLabel(detail, latest?.dataset_version_number ?? current?.number)}
                    </Link>
                ) : (
                    <Muted>None</Muted>
                )}
            </Row>
            {newer && detail && (
                <Row label="Newer data">
                    <Clipped
                        text={`${datasetLabel(detail, newer.number)} · ${count(newer.counts.eval ?? 0)} held out · scores the next version`}
                    />
                </Row>
            )}
        </Group>
    );
}

function Scoring({
    detail,
    edit,
}: {
    detail: ModelDetail;
    edit: (editing: Editing, label: string) => ReactNode;
}) {
    const presets = usePresets();
    const options = useGraderOptions(detail);
    const judgeName = useJudgeName(detail);
    const names = detail.graders.map((item) => item.name);
    const preset = presets.data?.presets.find((item) => item.key === detail.preset);
    const labels = names.map(
        (name) => options.find((option) => option.value === name)?.label ?? metricName(name),
    );
    const judged = names.includes(JUDGE);
    const rubric = detail.judge.rubric ?? detail.judge.default_rubric ?? "";
    return (
        <Group title="Scoring">
            <Row label="Answers" edit={edit("answers", "Edit answers")}>
                <Clipped
                    text={contractSentence(
                        detail.contract,
                        detail.contract_number,
                        detail.preset,
                        detail.database,
                    )}
                />
            </Row>
            <Row label="Graders" edit={edit("graders", "Edit graders")}>
                {labels.length > 0 ? <Clipped text={labels.join(", ")} /> : <Muted>None</Muted>}
            </Row>
            {judgeShown(detail, Boolean(preset?.rubric), names) && (
                <Row label="Judge" edit={edit("graders", "Edit judge")}>
                    {judged ? <Clipped text={judgeName} /> : <Muted>Not used</Muted>}
                </Row>
            )}
            {judged && (
                <Row label="Rubric" edit={edit("rubric", "Edit rubric")}>
                    <Clipped text={rubric.split("\n").find((line) => line.trim()) ?? ""} />
                </Row>
            )}
        </Group>
    );
}

function Rule({
    detail,
    versions,
    edit,
}: {
    detail: ModelDetail;
    versions: VersionInfo[];
    edit: (editing: Editing, label: string) => ReactNode;
}) {
    const rule = detail.promotion;
    const metric = metricName(mainMetricOf(versions, [])).toLowerCase();
    const thresholds = thresholdText(rule);
    const pencil = edit("rule", "Edit deploy rule");
    return (
        <Group title="Deploy rule" caption="Never re-scores">
            <Row label="Target" edit={pencil}>
                {rule.target === null || rule.target === undefined ? (
                    <Muted>Not set</Muted>
                ) : (
                    <Clipped
                        text={`${targetPercent(rule.target)} ${metric}${(rule.requires_target ?? true) ? " · needed to deploy" : " · not needed to deploy"}`}
                    />
                )}
            </Row>
            <Row label="Thresholds" edit={pencil}>
                {thresholds ? <Clipped text={thresholds} /> : <Muted>None</Muted>}
            </Row>
            <Row label="Beats live" edit={pencil}>
                {(rule.beats_live ?? true) ? (
                    <Clipped text={`At least as good on ${metric}`} />
                ) : (
                    <Muted>Off</Muted>
                )}
            </Row>
            <Row label="General ability" edit={pencil}>
                {rule.general_drop === null || rule.general_drop === undefined ? (
                    <Muted>Off</Muted>
                ) : (
                    <Clipped text={`At most ${Math.round(rule.general_drop * 100)} pts below v0`} />
                )}
            </Row>
        </Group>
    );
}

export function SetupPanel({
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
    const [editing, setEditing] = useState<Editing>(null);
    const builds = can.build && detail !== undefined;
    const preset = presets.data?.presets.find((item) => item.key === detail?.preset);
    const checked = builds && (preset?.checks.length ?? 0) > 0;
    const edit = (kind: Editing, label: string) =>
        builds ? <EditButton label={label} onClick={() => setEditing(kind)} /> : undefined;
    const shut = (open: boolean) => !open && setEditing(null);
    return (
        <PanelSection
            icon={IconScale}
            anchor="scoring"
            title="How it's scored"
            description="The same rows and graders score every version, so scores compare."
            flush
        >
            <div className="@container flex flex-col divide-y py-1">
                <GroupColumns
                    left={
                        <>
                            <TestedOn
                                row={row}
                                detail={detail}
                                versions={versions}
                                builds={builds}
                            />
                            {detail && checked && (
                                <AnswerChecksGroup slug={detail.slug} enabled={checked} />
                            )}
                        </>
                    }
                    right={
                        detail ? (
                            <>
                                <Scoring detail={detail} edit={edit} />
                                <Rule detail={detail} versions={versions} edit={edit} />
                            </>
                        ) : null
                    }
                />
            </div>
            {builds && detail && (
                <>
                    <AnswersDialog
                        detail={detail}
                        open={editing === "answers"}
                        onOpenChange={shut}
                    />
                    <GradersDialog
                        key={JSON.stringify([detail.graders, detail.judge])}
                        row={row}
                        detail={detail}
                        versions={versions}
                        open={editing === "graders"}
                        onOpenChange={shut}
                    />
                    <RubricDialog detail={detail} open={editing === "rubric"} onOpenChange={shut} />
                    <RuleDialog
                        row={row}
                        detail={detail}
                        versions={versions}
                        open={editing === "rule"}
                        onOpenChange={shut}
                    />
                </>
            )}
        </PanelSection>
    );
}

export function TestExamplesPanel({ row, detail }: { row: ModelRow; detail: ModelDetail }) {
    const examples = useTestExamples(row.key);
    const [adding, setAdding] = useState<Adding>(null);
    const total = examples.data?.length;
    return (
        <PanelSection
            icon={IconListCheck}
            anchor="test-examples"
            title="Test examples"
            tip="The golden set: inputs with the answer they should get, checked by a person. Write them, import a file, pick dataset rows or save them from the Playground. Every version is scored on them, and no version trained after one joins trains on it."
            description={
                total === undefined
                    ? "Checked by a person; scored on every version."
                    : `${count(total)} in the golden set; scored on every version.`
            }
            actions={<AddExamplesMenu row={row} detail={detail} onAdd={setAdding} />}
            flush
        >
            <div className={FLUSH_GRID}>
                <TestExamples slug={row.key} />
            </div>
            <ExampleDialogs detail={detail} adding={adding} onAdding={setAdding} />
        </PanelSection>
    );
}
