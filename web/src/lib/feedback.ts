import type { FeedbackInfo, FeedbackStatus } from "~/api/feedbackQueries";

type Variant = "approval" | "success" | "warning";

export const FEEDBACK_PATH = "/feedback";
export const FEEDBACK_STATUSES: FeedbackStatus[] = ["pending", "accepted", "rejected"];

const DEFAULT_STATUSES: FeedbackStatus[] = ["pending"];
const ANY_STATUS = "all";

export function feedbackStatuses(value: string | undefined): FeedbackStatus[] {
    if (value === ANY_STATUS) {
        return [];
    }
    const picked = FEEDBACK_STATUSES.filter((status) => (value ?? "").split(",").includes(status));
    return picked.length > 0 ? picked : DEFAULT_STATUSES;
}

export function feedbackStatusParam(statuses: string[]): string {
    if (statuses.length === 0 || statuses.length === FEEDBACK_STATUSES.length) {
        return ANY_STATUS;
    }
    return statuses.join(",") === DEFAULT_STATUSES.join(",") ? "" : statuses.join(",");
}

const STATUS: Record<FeedbackStatus, { label: string; variant: Variant }> = {
    pending: { label: "To review", variant: "approval" },
    accepted: { label: "Accepted", variant: "success" },
    rejected: { label: "Rejected", variant: "warning" },
};

const SIGNALS: Record<FeedbackInfo["signal"], string | null> = {
    conflict: "People disagree",
    unsure: "No right answer given",
    none: null,
};

const ORIGINS: Record<string, string> = {
    api: "API",
    playground: "Playground",
    live: "Live scoring",
    labelling: "Labelling by a reference model",
};

export function feedbackStatusLabel(status: FeedbackStatus): string {
    return STATUS[status].label;
}

export function feedbackStatusVariant(status: FeedbackStatus): Variant {
    return STATUS[status].variant;
}

export function signalLabel(item: Pick<FeedbackInfo, "signal" | "agreement">): string | null {
    if (item.signal === "conflict" && (item.agreement ?? 1) < 1) {
        return "Answers disagree";
    }
    return SIGNALS[item.signal];
}

export function originLabel(origin: string): string {
    return ORIGINS[origin] ?? origin;
}

const GOLDEN_ORIGINS: Record<string, string> = {
    playground: "Playground test example",
    evaluation: "Golden set, written on the model",
    import: "Golden set, imported",
    dataset: "Golden set, picked from the dataset",
};

export function fromLabel(item: FeedbackInfo): string {
    return item.held_out
        ? (GOLDEN_ORIGINS[item.origin] ?? "Golden set example")
        : originLabel(item.origin);
}

export function ratingLabel(rating: FeedbackInfo["rating"]): string {
    return rating === "up" ? "Marked right" : "Marked wrong";
}

export function feedbackHref(id: number): string {
    return `${FEEDBACK_PATH}?item=${id}`;
}

export const HIDDEN_CONTENT =
    "Kept, hidden: the model answers from documents in access groups you are not in.";

export function shownInput(item: { input: string; content?: boolean }): string {
    return item.content === false ? HIDDEN_CONTENT : item.input;
}
