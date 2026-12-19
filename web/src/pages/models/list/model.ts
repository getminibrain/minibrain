import type { ModelRow, ModelUsage, ModelVersionRow } from "~/api/client";
import type { components } from "~/api/schema";
import { failingShare } from "~/components/models/ModelMetrics";
import type { StatusDotState, Tone } from "~/components/models/StatusText";
import { costText } from "~/lib/cost";
import { deployReady } from "~/lib/deployReady";
import { percent, pointsSize } from "~/lib/format";
import { modelDataHref, modelPageHref } from "~/lib/modelLinks";
import { UNLOADED, loadsNext, unloadedDetail } from "~/lib/onDemand";
import { gpuPerMillionTokens, gpuTime } from "~/lib/traffic";

export type Replica = components["schemas"]["ServingReplica"];

export type ListModel = {
    id: string;
    kind: "custom" | "base";
    key: string;
    name: string;
    row: ModelRow;
    variants: ModelRow[];
    versions: ModelVersionRow[];
    baseGroup: string | null;
    baseName: string | null;
};

export type StatusKind =
    | "teardown"
    | "health"
    | "unhealthy"
    | "failing"
    | "failed"
    | "cancelled"
    | "training"
    | "transfer"
    | "update"
    | "setup"
    | "starting"
    | "on"
    | "unloaded"
    | "off";

export type JobLink = { id: number; kind: string };

function jobOf(id: number | null | undefined, kind: string): JobLink | null {
    return id === null || id === undefined ? null : { id, kind };
}

export type StatusHint = { text: string; href: string };

export type StatusLine = {
    kind: StatusKind;
    text: string;
    tone: Tone | null;
    row: ModelRow;
    hint?: StatusHint;
    detail?: string;
    href?: string;
    version?: number;
    progress?: number | null;
    waiting?: boolean;
    state?: StatusDotState;
    job?: JobLink | null;
};

const ATTENTION: StatusKind[] = [
    "teardown",
    "health",
    "unhealthy",
    "failing",
    "failed",
    "training",
    "transfer",
    "update",
];
const PROBLEMS: StatusKind[] = ["teardown", "health", "transfer", "failed", "unhealthy", "failing"];
const FAILING_SHARE = 0.01;
const SAME = 0.0005;
const SHOWN_VERSIONS = 5;
export const BASELINE_HINT = "Prompt only, not fine-tuned";

export function pct(value: number | null | undefined): string {
    return percent(value);
}

export function points(delta: number): string {
    const value = pointsSize(delta);
    return delta > 0 ? `+${value}` : delta < 0 ? `−${value}` : "±0.0";
}

export function versionKey(slug: string, number: number): string {
    return `${slug}@${number}`;
}

export function variantKey(row: ModelRow): string {
    return `variant:${row.key}`;
}

function baseGroupOf(row: ModelRow): string {
    return row.catalog_id ?? row.key;
}

function bySize(left: ModelRow, right: ModelRow): number {
    return (right.size_bytes ?? 0) - (left.size_bytes ?? 0) || left.key.localeCompare(right.key);
}

export function isDeployed(row: ModelRow): boolean {
    return row.deployment.state !== "not_deployed";
}

function leadOf(variants: ModelRow[]): ModelRow {
    return variants.find(isDeployed) ?? variants[0];
}

function baseGroups(rows: ModelRow[]): ListModel[] {
    const groups = new Map<string, ModelRow[]>();
    for (const row of rows.filter((item) => item.kind === "base")) {
        groups.set(baseGroupOf(row), [...(groups.get(baseGroupOf(row)) ?? []), row]);
    }
    return [...groups.entries()].map(([group, members]) => {
        const variants = [...members].sort(bySize);
        const lead = leadOf(variants);
        return {
            id: `group:${group}`,
            kind: "base",
            key: group,
            name: variants.length > 1 ? (lead.catalog_name ?? lead.name) : lead.name,
            row: lead,
            variants,
            versions: [],
            baseGroup: group,
            baseName: null,
        };
    });
}

export function listModels(rows: ModelRow[]): ListModel[] {
    const bases = new Map(rows.filter((row) => row.kind === "base").map((row) => [row.key, row]));
    const custom = rows
        .filter((row) => row.kind === "custom")
        .map((row): ListModel => {
            const base = bases.get(row.base_model ?? "");
            return {
                id: `custom:${row.key}`,
                kind: "custom",
                key: row.key,
                name: row.name,
                row,
                variants: [],
                versions: row.versions ?? [],
                baseGroup: base ? baseGroupOf(base) : row.base_model,
                baseName: base?.name ?? row.base_model,
            };
        });
    return [...custom, ...baseGroups(rows)];
}

export function childCount(model: ListModel): number {
    return model.kind === "base" ? model.variants.length : model.versions.length;
}

export function hrefOf(model: ListModel): string {
    return modelPageHref(model.row.key);
}

export function liveOf(model: ListModel): ModelVersionRow | undefined {
    return model.versions.find((version) => version.live);
}

export function scoredVersions(model: ListModel): ModelVersionRow[] {
    return model.versions
        .filter((version) => version.score !== null && version.score !== undefined)
        .sort((left, right) => left.number - right.number);
}

export function baselineOf(model: ListModel): ModelVersionRow | undefined {
    return model.versions.find((version) => isBaseline(version) && version.score != null);
}

export function bestOf(model: ListModel): ModelVersionRow | undefined {
    return scoredVersions(model)
        .filter((version) => !isBaseline(version) && version.status === "ready")
        .sort((left, right) => (right.score ?? 0) - (left.score ?? 0))[0];
}

export function headlineOf(model: ListModel): ModelVersionRow | undefined {
    return (
        liveOf(model) ??
        model.versions.find((version) => version.score !== null && version.score !== undefined)
    );
}

export function settled(model: ListModel): boolean {
    return model.kind === "base" || model.versions.some((version) => version.status === "ready");
}

function deltaOf(model: ListModel, version: ModelVersionRow): number | null {
    const live = liveOf(model);
    if (!live || live.number === version.number || live.score == null || version.score == null) {
        return null;
    }
    return version.score - live.score;
}

function goesLive(version: ModelVersionRow): boolean {
    return (
        version.status === "ready" &&
        !version.base_refusal &&
        (version.promotion?.passed === true || version.was_live === true)
    );
}

export function canMakeLive(model: ListModel, version: ModelVersionRow): boolean {
    return !model.row.teardown && !version.live && goesLive(version);
}

function readyToDeploy(version: ModelVersionRow): boolean {
    return deployReady(version, Boolean(version.live));
}

function readyOf(model: ListModel): ModelVersionRow | undefined {
    return model.versions
        .filter(readyToDeploy)
        .sort(
            (left, right) => (right.score ?? -1) - (left.score ?? -1) || right.number - left.number,
        )[0];
}

function beatsLive(model: ListModel, version: ModelVersionRow): boolean {
    const delta = deltaOf(model, version);
    return readyToDeploy(version) && delta !== null && delta > SAME;
}

export function candidateOf(model: ListModel): ModelVersionRow | undefined {
    const best = readyOf(model);
    return best && beatsLive(model, best) ? best : undefined;
}

function isBusy(version: ModelVersionRow): boolean {
    return version.status === "training" || version.status === "evaluating";
}

function busyVersions(model: ListModel): ModelVersionRow[] {
    return model.versions.filter(isBusy);
}

export function busyVersion(model: ListModel): ModelVersionRow | undefined {
    const busy = busyVersions(model);
    return busy.find((version) => !version.queued && !version.paused) ?? busy[0];
}

export function isBaseline(version: Pick<ModelVersionRow, "number" | "kind">): boolean {
    return version.kind === "prompt" && version.number === 0;
}

export function deleteBlock(
    version: Pick<ModelVersionRow, "number" | "kind" | "status">,
): string | null {
    if (isBaseline(version)) {
        return `v${version.number} is the baseline`;
    }
    return version.status === "deleting" ? `v${version.number} is being deleted` : null;
}

export function deleteReason(
    version: Pick<ModelVersionRow, "number" | "kind" | "status">,
): string | null {
    if (isBaseline(version)) {
        return "Every version is scored against the baseline. Delete the model to remove it.";
    }
    return version.status === "deleting" ? "It is already being deleted." : null;
}

export function versionName(version: Pick<ModelVersionRow, "number" | "kind">): string {
    return isBaseline(version) ? `v${version.number} · Baseline` : `v${version.number}`;
}

type ScoreNote = { kind: "beats"; delta: number } | { kind: "below"; reason: string };

export function scoreNote(model: ListModel, version: ModelVersionRow): ScoreNote | null {
    if (version.score == null || version.live || isBaseline(version)) {
        return null;
    }
    if (version.promotion?.passed === false) {
        const missed = version.promotion.checks.filter((check) => !check.passed);
        const reason = missed.map((check) => `${check.name}: ${check.detail}`).join("; ");
        return { kind: "below", reason: reason || "The deploy rule was not met." };
    }
    const delta = deltaOf(model, version);
    return delta !== null && delta > SAME ? { kind: "beats", delta } : null;
}

function percentage(value: number | null | undefined): string {
    return value === null || value === undefined ? "" : ` ${Math.round(value * 100)}%`;
}

function lastPart(label: string): string {
    return label.split(" · ").at(-1) ?? label;
}

function failing(row: ModelRow): StatusLine | null {
    const usage = row.usage;
    if (!isDeployed(row) || failingShare(usage) < FAILING_SHARE) {
        return null;
    }
    return {
        kind: "failing",
        text: `${Math.round(failingShare(usage) * 100)}% of requests failing`,
        tone: "destructive",
        detail: `${usage?.failed ?? 0} of ${usage?.total ?? 0} requests in the last 7 days failed.`,
        row,
    };
}

function blocked(row: ModelRow): StatusLine | null {
    if (row.teardown) {
        return { kind: "teardown", text: row.teardown.label, tone: "info", row };
    }
    if (row.health) {
        return { kind: "health", text: row.health.label, tone: "destructive", row };
    }
    return null;
}

function down(row: ModelRow): StatusLine | null {
    if (row.deployment.state !== "unhealthy") {
        return null;
    }
    const failure = row.deployment.failure;
    return {
        kind: "unhealthy",
        text: failure ? `Down · ${failure.label}` : "Down",
        tone: "destructive",
        detail: failure?.text ?? "Its engine failed without saying why.",
        href: modelPageHref(row.key, "monitoring"),
        row,
    };
}

function serving(row: ModelRow): StatusLine | null {
    return blocked(row) ?? down(row) ?? failing(row);
}

function versioned(row: ModelRow, text: string): string {
    const live = row.kind === "custom" ? row.current_version : null;
    return live === null || live === undefined ? text : `${text} · v${live}`;
}

function startingLine(row: ModelRow): StatusLine {
    const failure = row.deployment.failure;
    const blocked = row.deployment.waiting_for;
    if (blocked) {
        return {
            kind: "starting",
            text: versioned(row, blocked.label),
            tone: "warning",
            detail: blocked.fix,
            waiting: true,
            row,
        };
    }
    if (failure) {
        return {
            kind: "starting",
            text: `Restarting · ${failure.label}`,
            tone: "warning",
            detail: failure.text,
            href: modelPageHref(row.key, "monitoring"),
            row,
        };
    }
    return {
        kind: "starting",
        text: versioned(row, lastPart(row.deployment.label)),
        tone: "info",
        waiting: row.deployment.waiting,
        row,
    };
}

function deployedLine(row: ModelRow): StatusLine {
    if (row.deployment.state === "starting") {
        return startingLine(row);
    }
    if (row.deployment.state === "unloaded") {
        return {
            kind: "unloaded",
            text: `${versioned(row, UNLOADED)} · ${loadsNext(row)}`,
            tone: "neutral",
            state: "ready",
            detail: unloadedDetail(row),
            row,
        };
    }
    if (isDeployed(row)) {
        return {
            kind: "on",
            text: versioned(row, "Deployed"),
            tone: "success",
            state: "live",
            row,
        };
    }
    return { kind: "off", text: "Not deployed", tone: null, row };
}

type LiveState = {
    tone: Tone;
    text: string;
    state?: StatusDotState;
    active?: boolean;
    waiting?: boolean;
};

export function liveState(row: ModelRow): LiveState {
    if (row.deployment.state === "unhealthy") {
        return { tone: "destructive", text: "Down" };
    }
    if (row.deployment.state === "unloaded") {
        return { tone: "neutral", text: UNLOADED, state: "ready" };
    }
    if (row.deployment.state !== "starting") {
        return { tone: "success", text: "Deployed", state: "live" };
    }
    if (row.deployment.waiting_for) {
        return { tone: "warning", text: row.deployment.waiting_for.label, waiting: true };
    }
    if (row.deployment.waiting) {
        return { tone: "info", text: "Waiting for a machine", waiting: true };
    }
    return { tone: "info", text: row.deployment.failure ? "Restarting" : "Starting", active: true };
}

function workLine(model: ListModel): StatusLine | null {
    const row = model.row;
    const newest = model.versions[0];
    if (newest?.status === "failed") {
        return {
            kind: "failed",
            text: `v${newest.number} failed`,
            tone: "destructive",
            detail: newest.error || "The job failed without a message.",
            version: newest.number,
            row,
        };
    }
    if (newest?.status === "cancelled") {
        return {
            kind: "cancelled",
            text: `v${newest.number} cancelled`,
            tone: "neutral",
            state: "stopped",
            version: newest.number,
            row,
        };
    }
    const busy = busyVersion(model);
    if (busy) {
        const verb = busy.paused
            ? "paused"
            : busy.queued
              ? "queued"
              : busy.status === "training"
                ? "training"
                : "scoring";
        const others = busyVersions(model).length - 1;
        return {
            kind: "training",
            text: `v${busy.number} ${verb}${percentage(busy.progress)}${others > 0 ? ` · ${others} more` : ""}`,
            tone: busy.queued || busy.paused ? "neutral" : "info",
            version: busy.number,
            progress: busy.progress,
            waiting: busy.queued,
            state: busy.paused ? "paused" : undefined,
            job: jobOf(busy.job_id, busy.status === "training" ? "train" : "eval"),
            row,
        };
    }
    if (row.activity.state === "failed") {
        return {
            kind: "failed",
            text: row.activity.label,
            tone: "destructive",
            detail: row.error || "The last job failed without a message.",
            row,
        };
    }
    return null;
}

function idleLine(row: ModelRow): StatusLine {
    if (row.activity.state === "needs_examples") {
        if (isDeployed(row)) {
            return {
                ...deployedLine(row),
                hint: { text: "Needs data", href: modelDataHref(row.key) },
            };
        }
        return { kind: "setup", text: "Needs data", tone: null, row };
    }
    return deployedLine(row);
}

function customLine(model: ListModel): StatusLine {
    return (
        serving(model.row) ??
        baseTransferLine(model.row, "base") ??
        workLine(model) ??
        idleLine(model.row)
    );
}

function customLines(model: ListModel): StatusLine[] {
    const row = model.row;
    const stopped = blocked(row);
    if (stopped || !isDeployed(row)) {
        return [stopped ?? customLine(model)];
    }
    const work = failing(row) ?? workLine(model);
    return work ? [down(row) ?? deployedLine(row), work] : [down(row) ?? idleLine(row)];
}

const TRANSFERS = new Set(["downloading", "importing"]);

function transferLine(row: ModelRow, subject = ""): StatusLine | null {
    if (!TRANSFERS.has(row.availability.state)) {
        return null;
    }
    const downloading = row.availability.state === "downloading";
    return {
        kind: "transfer",
        text: `${downloading ? "Downloading" : "Importing"}${subject}${percentage(row.availability.progress)}`,
        tone: "info",
        progress: row.availability.progress,
        job: jobOf(row.availability.job_id, downloading ? "download" : "import"),
        row,
    };
}

export function baseTransferLine(row: ModelRow, base: string): StatusLine | null {
    return row.kind === "custom" ? transferLine(row, ` ${base}`) : null;
}

export function variantLine(row: ModelRow): StatusLine {
    if (row.teardown || row.health) {
        return serving(row) ?? deployedLine(row);
    }
    const moving = transferLine(row);
    if (moving) {
        return moving;
    }
    if (row.activity.state === "running" || row.activity.state === "queued") {
        return {
            kind: "transfer",
            text: `${row.activity.label}${percentage(row.activity.progress)}`,
            tone: "info",
            progress: row.activity.progress,
            waiting: row.activity.state === "queued",
            job: jobOf(row.activity.job_id, row.activity.kind ?? "download"),
            row,
        };
    }
    if (row.activity.state === "failed") {
        return {
            kind: "failed",
            text: row.activity.label,
            tone: "destructive",
            detail: row.error || "The last job failed without a message.",
            row,
        };
    }
    const problem = serving(row);
    if (problem) {
        return problem;
    }
    if (row.availability.state === "not_downloaded") {
        return { kind: "off", text: "Not downloaded", tone: null, row };
    }
    return deployedLine(row);
}

function baseLine(model: ListModel): StatusLine {
    const lines = model.variants.map(variantLine);
    const problem = lines.find((line) => PROBLEMS.includes(line.kind));
    if (problem) {
        return problem;
    }
    const update = model.variants.find(
        (row) => row.update_available && row.availability.state === "available",
    );
    if (update) {
        const single = model.variants.length === 1;
        return {
            kind: "update",
            text: single
                ? "Update available"
                : `${update.variant_label ?? update.name} has an update`,
            tone: "info",
            row: update,
        };
    }
    return model.variants.length === 1 ? lines[0] : deployedLine(model.row);
}

export function statusLine(model: ListModel): StatusLine {
    return model.kind === "custom" ? customLine(model) : baseLine(model);
}

export function statusLines(model: ListModel): StatusLine[] {
    return model.kind === "custom" ? customLines(model) : [baseLine(model)];
}

export function attention(model: ListModel): boolean {
    return ATTENTION.includes(statusLine(model).kind);
}

export function deployed(model: ListModel): boolean {
    return model.kind === "custom" ? isDeployed(model.row) : model.variants.some(isDeployed);
}

export function replicasOf(model: ListModel): Replica[] {
    if (model.kind === "custom") {
        return isDeployed(model.row) ? (model.row.replicas ?? []) : [];
    }
    return model.variants.filter(isDeployed).flatMap((row) => row.replicas ?? []);
}

function sumOf(values: number[][]): number[] {
    return (values[0] ?? []).map((_, index) =>
        values.reduce((sum, list) => sum + (list[index] ?? 0), 0),
    );
}

function latest(values: (string | null | undefined)[]): string | null {
    return (
        values
            .filter((value): value is string => Boolean(value))
            .sort()
            .at(-1) ?? null
    );
}

function highest(values: (number | null | undefined)[]): number | null {
    const found = values.filter((value): value is number => typeof value === "number");
    return found.length > 0 ? Math.max(...found) : null;
}

export function usageOf(model: ListModel): ModelUsage | null {
    if (model.kind === "custom") {
        return model.row.usage ?? null;
    }
    return combinedUsage(model.variants.map((row) => row.usage));
}

export function combinedUsage(usages: (ModelUsage | null | undefined)[]): ModelUsage | null {
    const used = usages.filter((usage): usage is ModelUsage => usage != null);
    if (used.length < 2) {
        return used[0] ?? null;
    }
    const total = (pick: (usage: ModelUsage) => number) =>
        used.reduce((sum, usage) => sum + pick(usage), 0);
    return {
        days: used[0].days,
        daily: sumOf(used.map((usage) => usage.daily)),
        total: total((usage) => usage.total),
        previous: total((usage) => usage.previous),
        failed: total((usage) => usage.failed),
        errors: total((usage) => usage.errors ?? 0),
        last_at: latest(used.map((usage) => usage.last_at)) ?? used[0].last_at,
        p50_ms: highest(used.map((usage) => usage.p50_ms)),
        p95_ms: highest(used.map((usage) => usage.p95_ms)),
        device_seconds: total((usage) => usage.device_seconds ?? 0),
        tokens: total((usage) => usage.tokens ?? 0),
    };
}

export function costOf(model: ListModel): ModelVersionRow["cost"] {
    return model.kind === "custom" ? (headlineOf(model)?.cost ?? null) : null;
}

export type CostShown = { text: string; estimated: boolean; thin?: boolean } | null;

export function costShown(
    usage: ModelUsage | null | undefined,
    cost: ModelVersionRow["cost"],
): CostShown {
    const tokens = usage?.tokens ?? 0;
    const measured = gpuPerMillionTokens({ device_seconds: usage?.device_seconds ?? 0, tokens });
    if (measured !== null) {
        return { text: gpuTime(measured), estimated: false };
    }
    if (cost) {
        return { text: costText(cost), estimated: true };
    }
    return usage?.total ? { text: "—", estimated: false, thin: true } : null;
}

export function updatedAt(model: ListModel): string {
    return latest([model.row.updated_at, ...model.variants.map((row) => row.updated_at)]) ?? "";
}

export function shownVersions(model: ListModel): ModelVersionRow[] {
    const pinned = model.versions.filter(
        (version) =>
            version.live || (isBusy(version) && !version.queued) || beatsLive(model, version),
    );
    const rest = model.versions.filter((version) => !pinned.includes(version));
    const picked = [...pinned, ...rest.slice(0, Math.max(0, SHOWN_VERSIONS - pinned.length))];
    return model.versions.filter((version) => picked.includes(version));
}

export function versionState(version: ModelVersionRow): {
    label: string;
    tone: Tone;
} {
    if (version.queued && (version.status === "training" || version.status === "evaluating")) {
        return { label: "Queued", tone: "neutral" };
    }
    if (version.status === "training") {
        return { label: "Training", tone: "info" };
    }
    if (version.status === "evaluating") {
        return { label: "Scoring", tone: "info" };
    }
    if (version.status === "failed") {
        return { label: "Failed", tone: "destructive" };
    }
    if (version.status === "deleting") {
        return { label: "Deleting", tone: "destructive" };
    }
    return version.live ? { label: "Live", tone: "success" } : { label: "Ready", tone: "neutral" };
}

function modelText(model: ListModel): string {
    return [
        model.name,
        model.row.description,
        model.key,
        model.baseName ?? "",
        ...model.row.tags,
        ...model.variants.map((row) => `${row.name} ${row.key}`),
    ]
        .join(" ")
        .toLowerCase();
}

export function versionMatches(version: ModelVersionRow, text: string): boolean {
    const number = /^v(\d+)$/.exec(text);
    if (number) {
        return version.number === Number(number[1]);
    }
    return `${versionName(version)} ${versionState(version).label} job #${version.job_id ?? ""}`
        .toLowerCase()
        .includes(text);
}

export function variantMatches(row: ModelRow, text: string): boolean {
    const state = isDeployed(row) ? "deployed" : "not deployed";
    return `${row.variant_label ?? ""} ${row.key} ${state}`.toLowerCase().includes(text);
}

export function childHits(model: ListModel, text: string): number {
    if (!text) {
        return 0;
    }
    return model.kind === "base"
        ? model.variants.filter((row) => variantMatches(row, text)).length
        : model.versions.filter((version) => versionMatches(version, text)).length;
}

export function matchesText(model: ListModel, text: string): boolean {
    return !text || modelText(model).includes(text) || childHits(model, text) > 0;
}
