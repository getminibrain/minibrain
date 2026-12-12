import { cn } from "obp-ui";

const LABEL_TONES = [
    "text-syntax-string",
    "text-syntax-keyword",
    "text-syntax-number",
    "text-syntax-function",
    "text-syntax-property",
];
const LABEL_MOST = 40;

function labelTone(label: string): string {
    let hash = 0;
    for (const char of label) {
        hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    }
    return LABEL_TONES[hash % LABEL_TONES.length];
}

export function isShortLabel(answer: string | null | undefined): answer is string {
    return (
        Boolean(answer) && (answer ?? "").length <= LABEL_MOST && !/[\n{}[\]]/.test(answer ?? "")
    );
}

export function LabelChip({ label, className }: { label: string; className?: string }) {
    return (
        <span
            className={cn(
                "inline-block max-w-full truncate rounded-md border border-current/35 px-1.5 align-middle font-mono text-sm leading-5",
                labelTone(label),
                className,
            )}
        >
            {label}
        </span>
    );
}
