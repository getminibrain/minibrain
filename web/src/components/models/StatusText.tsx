import { StatusDot, type StatusDotState, cn } from "obp-ui";
import type { ReactNode } from "react";

export type Tone = "success" | "info" | "warning" | "destructive" | "neutral";

export type { StatusDotState };

const OWN_TONE: ReadonlySet<StatusDotState> = new Set(["queued", "stopped", "paused"]);

function dotTone(tone: Tone, state: StatusDotState | undefined): Tone | undefined {
    return tone === "neutral" && state && OWN_TONE.has(state) ? undefined : tone;
}

export function dotState({
    state,
    active = false,
    waiting = false,
}: {
    state?: StatusDotState;
    active?: boolean;
    waiting?: boolean;
}): StatusDotState | undefined {
    if (state) {
        return state;
    }
    return waiting ? "queued" : active ? "working" : undefined;
}

export function percentOf(fraction: number | null | undefined): number | null {
    return fraction === null || fraction === undefined ? null : fraction * 100;
}

export function StatusText({
    tone,
    state,
    active = false,
    waiting = false,
    progress = null,
    since,
    detail,
    children,
    className,
}: {
    tone: Tone;
    state?: StatusDotState;
    active?: boolean;
    waiting?: boolean;
    progress?: number | null;
    since?: string | Date | null;
    detail?: string | null;
    children: ReactNode;
    className?: string;
}) {
    const shown = dotState({ state, active, waiting });
    return (
        <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap", className)}>
            <StatusDot
                state={shown}
                tone={dotTone(tone, shown)}
                active={active}
                waiting={waiting}
                progress={progress}
                since={since}
                detail={detail}
            />
            {children}
        </span>
    );
}

const SWEEP = {
    primary: "bg-primary/70",
    destructive: "bg-destructive/70",
};

export function ProgressBar({
    value,
    label,
    className = "w-24",
    tone = "primary",
}: {
    value: number | null | undefined;
    label: string;
    className?: string;
    tone?: keyof typeof SWEEP;
}) {
    if (value === null || value === undefined) {
        return (
            <span
                aria-hidden
                className={`block h-1 overflow-hidden rounded-sm bg-secondary ${className}`}
            >
                <span
                    className={`block h-full w-1/3 ${SWEEP[tone]} motion-safe:animate-[progress-sweep_2s_ease-in-out_infinite]`}
                />
            </span>
        );
    }
    return (
        <progress
            value={Math.round(value * 100)}
            max={100}
            aria-label={label}
            className={`block h-1 appearance-none overflow-hidden rounded-sm bg-secondary [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-secondary [&::-webkit-progress-value]:bg-primary ${className}`}
        />
    );
}
