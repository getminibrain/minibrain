export const ROLE_NAMES: Record<string, string> = {
    input: "Input",
    label: "Answer",
    context: "Context",
};

export const ANSWER = "answer";

export function answerRecord(record: unknown): unknown {
    if (record === null || typeof record !== "object" || !("label" in record)) {
        return record;
    }
    const { label, ...rest } = record as Record<string, unknown>;
    return { ...rest, [ANSWER]: label };
}
