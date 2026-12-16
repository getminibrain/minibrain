import {
    Popover,
    PopoverContent,
    PopoverTrigger,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
    cn,
} from "obp-ui";
import type { ReactNode } from "react";
import type { VersionInfo } from "~/api/client";
import { useDatasetVersions } from "~/api/dataQueries";
import { count, percent } from "~/lib/format";
import { trainingMethodOf } from "~/lib/modelLinks";
import { methodLabel } from "~/lib/trainingMethods";
import {
    type RunValues,
    type SettingChange,
    cappedRows,
    labelOf,
    presetChanges,
    recordedRun,
} from "./train/recipe";

const SETTINGS: Record<string, [string, (value: unknown) => string]> = {
    epochs: ["Epochs", String],
    learning_rate: ["Learning rate", String],
    rank: ["Rank", String],
    max_rows: ["Row limit", (value) => count(Number(value))],
    seq_len: ["Sequence length", (value) => count(Number(value))],
    strategy: ["Adapter", (value) => STRATEGIES[String(value)] ?? String(value)],
    alpha: ["Alpha", String],
    warmup: ["Warmup", (value) => percent(Number(value))],
    scheduler: ["Schedule", String],
    dropout: ["Dropout", String],
    weight_decay: ["Weight decay", String],
    general_share: ["General mix", (value) => percent(Number(value))],
    micro_batch: ["Batch", String],
    grad_accum: ["Accumulation", String],
    seed: ["Seed", String],
};

const STRATEGIES: Record<string, string> = { lora: "LoRA", qlora: "QLoRA", full: "None" };

const INLINE_CHANGES = 2;

const NO_LIMIT = "none";

type Change = { name: string; before: string; after: string };

type Available = (version: VersionInfo) => number | null;

function recipeOf(version: VersionInfo): Record<string, unknown> {
    return version.recipe as Record<string, unknown>;
}

function numberOf(value: unknown): number | null {
    const found = Number(value);
    return value === null || value === undefined || !Number.isFinite(found) ? null : found;
}

function shownSetting(version: VersionInfo, key: string, available: Available): unknown {
    const value = recipeOf(version)[key];
    if (key !== "max_rows" || value === undefined || value === null) {
        return value;
    }
    const rows = available(version);
    return rows !== null && cappedRows(numberOf(value), rows) === null ? NO_LIMIT : value;
}

function settingChanges(version: VersionInfo, other: VersionInfo, available: Available): Change[] {
    return Object.entries(SETTINGS).flatMap(([key, [name, format]]) => {
        const before = shownSetting(other, key, available);
        const after = shownSetting(version, key, available);
        if (after === undefined || after === null || before === undefined || before === null) {
            return [];
        }
        const text = (value: unknown) => (value === NO_LIMIT ? NO_LIMIT : format(value));
        return String(before) === String(after)
            ? []
            : [{ name, before: text(before), after: text(after) }];
    });
}

function rowsText(rows: number): string {
    return `${count(rows)} ${rows === 1 ? "row" : "rows"}`;
}

function dataText(version: VersionInfo, named: boolean): string {
    const number = `v${version.dataset_version_number ?? "–"}`;
    const label = named && version.dataset_slug ? `${version.dataset_slug} ${number}` : number;
    const feedback = version.dataset_version_feedback_rows ?? 0;
    return feedback > 0 ? `${label} + ${rowsText(feedback)} from feedback` : label;
}

function dataChange(version: VersionInfo, other: VersionInfo): Change | null {
    if (version.dataset_version_id === other.dataset_version_id) {
        return null;
    }
    const named = version.dataset_slug !== other.dataset_slug;
    const before = dataText(other, named);
    const after = dataText(version, named);
    return before === after
        ? {
              name: "Data",
              before: `${before}, ${rowsText(other.dataset_version_rows ?? 0)}`,
              after: `${after}, ${rowsText(version.dataset_version_rows ?? 0)}`,
          }
        : { name: "Data", before, after };
}

function lowerFirst(text: string): string {
    return text.charAt(0).toLowerCase() + text.slice(1);
}

function settingText(version: VersionInfo, key: string): string {
    const found = SETTINGS[key];
    return found ? `${lowerFirst(found[0])} ${found[1](recipeOf(version)[key])}` : key;
}

function changeText(version: VersionInfo, change: SettingChange): string {
    const found = SETTINGS[change.key];
    if (!found || change.before === null || change.after === null) {
        return settingText(version, change.key);
    }
    return `${lowerFirst(found[0])} ${found[1](change.before)} → ${found[1](change.after)}`;
}

function runValues(version: VersionInfo, available: Available): RunValues {
    const recipe = recipeOf(version);
    const overrides = Array.isArray(recipe.overrides) ? (recipe.overrides as string[]) : [];
    return {
        rank: numberOf(recipe.rank),
        epochs: numberOf(recipe.epochs),
        learningRate: numberOf(recipe.learning_rate),
        maxRows: numberOf(recipe.max_rows),
        available: available(version),
        overrides,
        method: trainingMethodOf(version.method) ?? "sft",
    };
}

export function presetText(version: VersionInfo, available: Available): string {
    const run = runValues(version, available);
    if (!recordedRun(run)) {
        return "Default settings";
    }
    const { basis, changes } = presetChanges(run);
    const label = labelOf(basis);
    return changes.length === 0
        ? `${label} preset`
        : `Changed from ${label}: ${changes.map((change) => changeText(version, change)).join(", ")}`;
}

function recorded(version: VersionInfo): boolean {
    const recipe = recipeOf(version);
    return Object.keys(SETTINGS).some((key) => recipe[key] !== undefined && recipe[key] !== null);
}

function methodChange(version: VersionInfo, other: VersionInfo): Change | null {
    const before = methodLabel(other.method);
    const after = methodLabel(version.method);
    return before === after ? null : { name: "Method", before, after };
}

function changesFrom(version: VersionInfo, other: VersionInfo, available: Available): Change[] {
    const method = methodChange(version, other);
    const settings = settingChanges(version, other, available).filter(
        (change) => !method || change.name !== SETTINGS.strategy[0],
    );
    return [method, dataChange(version, other), ...settings].filter(
        (change): change is Change => change !== null,
    );
}

function ChangeItem({ change }: { change: Change }) {
    return (
        <span className="whitespace-nowrap">
            {change.name}{" "}
            <span className="text-foreground tabular-nums">
                {change.before} → {change.after}
            </span>
        </span>
    );
}

function ChangeTable({
    changes,
    before,
    after,
}: { changes: Change[]; before: string; after: string }) {
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Setting</TableHead>
                    <TableHead>{before}</TableHead>
                    <TableHead>{after}</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {changes.map((change) => (
                    <TableRow key={change.name}>
                        <TableCell className="text-muted-foreground">{change.name}</TableCell>
                        <TableCell className="tabular-nums">{change.before}</TableCell>
                        <TableCell className="font-semibold tabular-nums">{change.after}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}

function MoreChanges({
    changes,
    hidden,
    before,
    after,
}: { changes: Change[]; hidden: number; before: string; after: string }) {
    return (
        <Popover>
            <PopoverTrigger asChild>
                <button type="button" className="text-primary hover:underline">
                    {`+${hidden} more`}
                </button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-auto min-w-80 max-w-xl p-0">
                <div className="border-b px-3 py-2 text-sm text-muted-foreground">
                    {`${changes.length} changes from ${before}`}
                </div>
                <ChangeTable changes={changes} before={before} after={after} />
            </PopoverContent>
        </Popover>
    );
}

export function ChangesNote({
    version,
    other,
    label,
    available,
}: {
    version: VersionInfo;
    other: VersionInfo | undefined;
    label: string;
    available: Available;
}) {
    if (!other || !recorded(other)) {
        return null;
    }
    const changes = changesFrom(version, other, available);
    if (changes.length === 0) {
        return <Note>{`Same settings and data as ${label}`}</Note>;
    }
    const inline =
        changes.length <= INLINE_CHANGES + 1 ? changes : changes.slice(0, INLINE_CHANGES);
    const hidden = changes.length - inline.length;
    return (
        <Note>
            {`Changed from ${label}: `}
            {inline.map((change, index) => (
                <span key={change.name}>
                    {index > 0 && " · "}
                    <ChangeItem change={change} />
                </span>
            ))}
            {hidden > 0 && (
                <>
                    {" · "}
                    <MoreChanges
                        changes={changes}
                        hidden={hidden}
                        before={`v${other.number}`}
                        after={`v${version.number}`}
                    />
                </>
            )}
        </Note>
    );
}

export function useAvailableRows(version: VersionInfo): Available {
    const data = useDatasetVersions(version.dataset_slug ?? "", version.kind !== "prompt");
    return (item) => {
        const found = data.data?.find((entry) => entry.id === item.dataset_version_id);
        return found ? (found.counts.train ?? 0) + (found.feedback_rows ?? 0) : null;
    };
}

export function useTrainedRows(version: VersionInfo): number | null {
    const recipe = recipeOf(version);
    const measured = Number(recipe.examples);
    const data = useDatasetVersions(
        version.dataset_slug ?? "",
        version.kind !== "prompt" && !(measured > 0),
    );
    if (measured > 0) {
        return measured;
    }
    const found = data.data?.find((item) => item.id === version.dataset_version_id);
    const rows = found?.counts.train;
    if (rows === undefined) {
        return null;
    }
    const cap = Number(recipe.max_rows);
    return cap > 0 ? Math.min(rows, cap) : rows;
}

export const NOTE_TONES = {
    muted: "text-muted-foreground",
    warning: "text-warning",
    destructive: "text-destructive",
};

export function Note({
    children,
    tone = "muted",
}: { children: ReactNode; tone?: keyof typeof NOTE_TONES }) {
    return <p className={cn("min-h-5 truncate text-sm", NOTE_TONES[tone])}>{children}</p>;
}
