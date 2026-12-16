import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

type Schemas = components["schemas"];

export type ModelDetail = Schemas["ModelDetail"];
export type ModelAvatar = Schemas["ModelAvatar"];
export type BaseRemoval = Schemas["BaseRemoval"];
export type LabelProposal = Schemas["LabelProposal"];
export type OutputSuggestion = Schemas["OutputSuggestion"];
export type DemoDataInfo = Schemas["DemoDataInfo"];
export type VersionInfo = Schemas["VersionInfo"];
export type PromptLayout = Schemas["PromptLayout"];
export type GeneralAbilityInfo = Schemas["GeneralAbilityInfo"];
export type LiveScoringInfo = Schemas["LiveScoringInfo"];
export type LiveScoresReport = Schemas["LiveScoresReport"];
export type FailureModeInfo = Schemas["FailureModeInfo"];
export type FailureExample = Schemas["FailureExample"];
export type JobInfo = Schemas["JobInfo"];
export type JobDetail = Schemas["JobDetail"];
export type JobWait = Schemas["JobWait"];
export type PoolWait = Schemas["PoolWait"];
export type WaitLine = Schemas["WaitLine"];
export type JobMetrics = Schemas["JobMetrics"];
export type TrainingMetrics = Schemas["TrainingMetrics"];
export type JobUsage = Schemas["JobUsage"];
export type PreviewResponse = Schemas["PreviewResponse"];
export type QueryResponse = Schemas["QueryResponse"];
export type ExampleInfo = Schemas["ExampleInfo"];
export type KeyInfo = Schemas["KeyInfo"];
export type KeyCreated = Schemas["KeyCreated"];
export type ModelRef = Schemas["ModelRef"];
export type ModelUsage = Schemas["Usage"];
export type ModelVersionRow = Schemas["VersionRow"];
export type DatasetSummary = Schemas["DatasetSummary"];
export type SourceSummary = Schemas["SourceSummary"];
export type SourceAdded = Schemas["SourceAdded"];
export type NameTaken = Schemas["NameTaken"];
export type NameTakenInfo = Schemas["NameTakenInfo"];
type Uploaded = SourceAdded | { outcome: "name_taken"; taken: NameTakenInfo };
export type MappingInfo = Schemas["MappingInfo"];
export type LabelCount = Schemas["LabelCount"];
export type ColumnStats = Schemas["ColumnStats"];
export type SourceStats = Schemas["SourceStats"];
export type PresetInfo = Schemas["PresetInfo"];
export type PresetsResponse = Schemas["PresetsResponse"];
export type GraderConfig = Schemas["GraderConfig"];
export type PromotionInfo = Schemas["PromotionInfo"];
export type ThresholdInfo = Schemas["ThresholdInfo"];
export type ContractInfo = Schemas["ContractInfo"];
export type RuleCheck = Schemas["RuleCheckInfo"];
export type ExampleAnswer = Schemas["ExampleAnswer"];
export type AnswerSide = Schemas["AnswerSide"];
export type FieldAnswer = Schemas["FieldAnswer"];
export type SqlAnswer = Schemas["SqlAnswer"];
export type QueryRunInfo = Schemas["QueryRunInfo"];
export type SqlDatabaseOption = Schemas["SqlDatabaseOption"];
export type SqlDatabaseInfo = Schemas["SqlDatabaseInfo"];
export type SqlDatabaseChoice = Schemas["SqlDatabaseChoice"];
export type ModelRow = Schemas["ModelRow"];
export type VersionFiles = Schemas["VersionFiles"];
export type ExportInfo = Schemas["ExportInfo"];
export type NextAction = Schemas["NextAction"];
export type BaseOptions = Schemas["BaseOptions"];
export type BaseChoice = Schemas["BaseChoice"];
export type BaseModelDetail = Schemas["BaseModelDetail"];
export type CatalogResponse = Schemas["CatalogResponse"];
export type CatalogEntry = Schemas["CatalogEntry"];
export type CatalogVariantInfo = Schemas["CatalogVariantInfo"];
export type FitInfo = Schemas["FitInfo"];
export type Placement = Schemas["Placement"];
export type GgufSuggestion = Schemas["GgufSuggestion"];
export type PoolPlacement = Schemas["PoolPlacement"];
export type ImportCheck = Schemas["ImportCheck"];
export type TrainFitInfo = Schemas["TrainFitInfo"];

const CSRF_HEADER = "X-CSRF-Token";
const BACKGROUND_HEADER = "X-Minibrain-Background";
const ACTIVE_FOR_MS = 60_000;
const INPUT_EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const signedOutListeners = new Set<() => void>();
const idleListeners = new Set<() => void>();
let csrfToken: string | null = null;
let lastInput = Date.now();
let idleEnd: number | null = null;

export function setCsrfToken(token: string | null): void {
    csrfToken = token;
}

export function onSignedOut(listener: () => void): () => void {
    signedOutListeners.add(listener);
    return () => signedOutListeners.delete(listener);
}

export function markActivity(): void {
    lastInput = Date.now();
}

export function lastActivity(): number {
    return lastInput;
}

export function idleEndsAt(): number | null {
    return idleEnd;
}

export function onIdleEnd(listener: () => void): () => void {
    idleListeners.add(listener);
    return () => idleListeners.delete(listener);
}

function setIdleEnd(next: number | null): void {
    idleEnd = next;
    for (const listener of idleListeners) {
        listener();
    }
}

if (typeof window !== "undefined") {
    for (const name of INPUT_EVENTS) {
        window.addEventListener(name, markActivity, { capture: true, passive: true });
    }
}

function guarded(method: string, headers: Headers): Headers {
    if (csrfToken && !SAFE_METHODS.has(method.toUpperCase())) {
        headers.set(CSRF_HEADER, csrfToken);
    }
    if (Date.now() - lastInput > ACTIVE_FOR_MS) {
        headers.set(BACKGROUND_HEADER, "1");
    }
    return headers;
}

export function withCsrf(request: Request): Request {
    return new Request(request, { headers: guarded(request.method, new Headers(request.headers)) });
}

let signedOutReason: string | null = null;

function reasonText(header: string): string | null {
    const [kind, amount] = header.split(":");
    const count = Number(amount);
    if (kind === "idle" && count > 0) {
        return count % 60 === 0
            ? `You were signed out after ${count / 60} ${count === 60 ? "hour" : "hours"} without activity.`
            : `You were signed out after ${count} ${count === 1 ? "minute" : "minutes"} without activity.`;
    }
    if (kind === "expired" && count > 0) {
        return count % 24 === 0
            ? `Your sign-in reached its ${count / 24}-day limit.`
            : `Your sign-in reached its ${count}-hour limit.`;
    }
    return null;
}

export function signOutReason(): string | null {
    return signedOutReason;
}

export function clearSignOutReason(): void {
    signedOutReason = null;
}

function noticeSignedOut(response: Response): Response {
    const ended = response.headers.get("x-signed-out");
    const left = Number(response.headers.get("x-signed-out-in") ?? Number.NaN);
    if (Number.isFinite(left)) {
        setIdleEnd(Date.now() + left * 1000);
    }
    if (ended) {
        signedOutReason = reasonText(ended) ?? signedOutReason;
    }
    if (response.status === 401 || ended) {
        setIdleEnd(null);
        for (const listener of signedOutListeners) {
            listener();
        }
    }
    return response;
}

export async function apiFetch(url: string, init: RequestInit = {}): Promise<Response> {
    const method = init.method ?? "GET";
    const headers = guarded(method, new Headers(init.headers));
    return noticeSignedOut(await settled(fetch(url, { ...init, headers })));
}

export async function stayActive(): Promise<void> {
    markActivity();
    await apiFetch("/api/auth/session");
}

export async function checkSignedIn(): Promise<void> {
    await apiFetch("/api/auth/session");
}

export const api = createClient<paths>();

api.use({
    onRequest({ request }) {
        guarded(request.method, request.headers);
        return request;
    },
    onResponse({ response }) {
        return noticeSignedOut(response);
    },
});

type Failure = { detail?: unknown; error?: { message?: unknown } };
type Outcome<T> = { data?: T; error?: unknown; response: Response };

const UNREACHABLE = "minibrain isn't responding. It may be restarting; try again in a moment.";
const GATEWAY_ERRORS = new Set([502, 503, 504]);

export class ApiError extends Error {
    readonly status: number | null;
    readonly body: unknown;
    readonly path: string | null;
    readonly requestId: string | null;

    constructor(
        message: string,
        status: number | null,
        body: unknown = null,
        response: Response | null = null,
    ) {
        super(message);
        this.name = "ApiError";
        this.status = status;
        this.body = body;
        this.path = response ? pathOf(response.url) : null;
        this.requestId = response?.headers.get("x-request-id") ?? null;
    }

    get unreachable(): boolean {
        return this.status === null || this.message === UNREACHABLE;
    }
}

function pathOf(url: string): string | null {
    if (!url) {
        return null;
    }
    const parsed = new URL(url, window.location.origin);
    return `${parsed.pathname}${parsed.search}`;
}

export function errorStatus(error: unknown): number | null {
    return error instanceof ApiError ? error.status : null;
}

export function isUnreachable(error: unknown): boolean {
    return error instanceof ApiError && error.unreachable;
}

export function retryable(failures: number, error: unknown): boolean {
    const status = errorStatus(error);
    return failures < 3 && (status === null || status >= 500 || status === 429);
}

function failed(error: unknown, response: Response): ApiError {
    return new ApiError(describeError(error, response), response.status, error ?? null, response);
}

type Invalid = { loc?: unknown[]; msg?: string };

function fieldLabel(loc: unknown[] | undefined): string | null {
    const field = loc?.filter((part) => typeof part === "string" && part !== "body").at(-1);
    if (typeof field !== "string") {
        return null;
    }
    const words = field.replaceAll("_", " ");
    return words.charAt(0).toUpperCase() + words.slice(1);
}

function sentence(text: string): string {
    const trimmed = text.replace(/^Value error, /, "");
    return trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
}

function invalidText(item: unknown): string {
    const { loc, msg } = (item ?? {}) as Invalid;
    if (typeof msg !== "string") {
        return String(item);
    }
    const label = fieldLabel(loc);
    return label ? `${label}: ${sentence(msg)}` : sentence(msg);
}

function describeError(error: unknown, response: Response): string {
    const detail = (error as Failure | undefined)?.detail;
    const message = (error as Failure | undefined)?.error?.message;
    if (typeof message === "string") {
        return message;
    }
    if (typeof detail === "string") {
        return detail;
    }
    if (Array.isArray(detail)) {
        return detail.map(invalidText).join("; ");
    }
    if (
        GATEWAY_ERRORS.has(response.status) ||
        (response.status === 500 && !response.headers.get("x-request-id"))
    ) {
        return UNREACHABLE;
    }
    if (response.status >= 500) {
        return "Something went wrong on the server.";
    }
    return `Request failed (${response.status})`;
}

function bodyOf(response: Response): Promise<unknown> {
    return response.json().catch(() => null);
}

async function settled<T>(request: Promise<T>): Promise<T> {
    try {
        return await request;
    } catch (error) {
        throw error instanceof TypeError ? new ApiError(UNREACHABLE, null) : error;
    }
}

export async function unwrap<T>(request: Promise<Outcome<T>>): Promise<T> {
    const { data, error, response } = await settled(request);
    if (!response.ok || data === undefined) {
        throw failed(error, response);
    }
    return data;
}

export async function succeed(request: Promise<Outcome<unknown>>): Promise<void> {
    const { error, response } = await settled(request);
    if (!response.ok) {
        throw failed(error, response);
    }
}

export async function removed(request: Promise<Outcome<unknown>>): Promise<void> {
    const { error, response } = await settled(request);
    if (!response.ok && response.status !== 404) {
        throw failed(error, response);
    }
}

function isNameTaken(body: unknown): body is NameTakenInfo {
    return typeof (body as Partial<NameTakenInfo> | null)?.suggestion === "string";
}

export async function uploadFile(
    file: File,
    nameTaken: NameTaken = "keep_both",
): Promise<Uploaded> {
    const form = new FormData();
    form.append("file", file);
    const response = await apiFetch(`/api/sources?name_taken=${nameTaken}`, {
        method: "POST",
        body: form,
    });
    const body = await bodyOf(response);
    if (response.status === 409 && isNameTaken(body)) {
        return { outcome: "name_taken", taken: body };
    }
    if (!response.ok || body === null) {
        throw failed(body, response);
    }
    return body as SourceAdded;
}

async function uploadDocument(
    slug: string,
    file: File,
    groups: string[],
): Promise<Schemas["IndexInfo"]> {
    const form = new FormData();
    form.append("files", file);
    form.append("access_groups", groups.join(","));
    const response = await apiFetch(`/api/models/${encodeURIComponent(slug)}/index/files`, {
        method: "POST",
        body: form,
    });
    const body = await bodyOf(response);
    if (!response.ok || body === null) {
        throw failed(body, response);
    }
    return body as Schemas["IndexInfo"];
}

export async function uploadDocuments(
    slug: string,
    files: File[],
    groups: string[],
): Promise<Schemas["IndexInfo"]> {
    let last: Schemas["IndexInfo"] | null = null;
    for (const file of files) {
        last = await uploadDocument(slug, file, groups);
    }
    if (last === null) {
        throw new Error("Pick at least one file.");
    }
    return last;
}

export type JobEvent = {
    id: number;
    attempt: number;
    kind: "state" | "event" | "log";
    source: "minibrain" | "library" | "system";
    level: "debug" | "info" | "warning" | "error";
    name: string | null;
    message: string;
    data: Record<string, unknown> | null;
    at: string;
};

export function jobEventsUrl(jobId: number): string {
    return `/api/jobs/${jobId}/events`;
}
