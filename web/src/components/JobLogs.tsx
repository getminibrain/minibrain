import {
    IconArrowBarToDown,
    IconArrowBarToUp,
    IconLogs,
    type TablerIcon,
} from "@tabler/icons-react";
import { Button, LogViewer, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import { type RefObject, useEffect, useLayoutEffect, useRef } from "react";
import type { JobInfo } from "~/api/client";
import { isActiveJob } from "~/api/queries";
import { useJobEvents } from "~/lib/jobs";
import { PanelSection } from "./Section";

const NEAR_END = 40;
const MAX_FRAMES = 60;
const STABLE_FRAMES = 3;

function logOf(box: RefObject<HTMLDivElement | null>): HTMLElement | null {
    return box.current?.querySelector<HTMLElement>('[role="log"]') ?? null;
}

function atEnd(log: HTMLElement): boolean {
    return log.scrollHeight - log.scrollTop - log.clientHeight < NEAR_END;
}

function settleAtEnd(log: HTMLElement, keep: () => boolean = () => true): () => void {
    let frame = 0;
    let left = MAX_FRAMES;
    let stable = 0;
    let height = -1;
    const step = () => {
        log.scrollTop = log.scrollHeight;
        stable = log.scrollHeight === height ? stable + 1 : 0;
        height = log.scrollHeight;
        left -= 1;
        if (left > 0 && stable < STABLE_FRAMES) {
            frame = window.requestAnimationFrame(() => keep() && step());
        }
    };
    step();
    return () => window.cancelAnimationFrame(frame);
}

const BACK_KEYS = new Set(["ArrowUp", "PageUp", "Home"]);

function useOpenAtEnd(box: RefObject<HTMLDivElement | null>, lines: number, finished: boolean) {
    const pinned = useRef(true);
    useEffect(() => {
        const log = logOf(box);
        if (!log) {
            return;
        }
        const release = () => {
            pinned.current = false;
        };
        const repin = () => {
            if (atEnd(log)) {
                pinned.current = true;
            }
        };
        const wheel = (event: WheelEvent) => event.deltaY < 0 && release();
        const key = (event: KeyboardEvent) => BACK_KEYS.has(event.key) && release();
        log.addEventListener("scroll", repin);
        log.addEventListener("wheel", wheel, { passive: true });
        log.addEventListener("keydown", key);
        log.addEventListener("pointerdown", release);
        log.addEventListener("touchstart", release, { passive: true });
        return () => {
            log.removeEventListener("scroll", repin);
            log.removeEventListener("wheel", wheel);
            log.removeEventListener("keydown", key);
            log.removeEventListener("pointerdown", release);
            log.removeEventListener("touchstart", release);
        };
    }, [box]);
    useLayoutEffect(() => {
        const log = logOf(box);
        if (!finished || lines === 0 || !log || !pinned.current) {
            return;
        }
        return settleAtEnd(log, () => pinned.current);
    }, [box, finished, lines]);
    return pinned;
}

function JumpButton({
    icon: Icon,
    label,
    disabled,
    onClick,
}: {
    icon: TablerIcon;
    label: string;
    disabled: boolean;
    onClick: () => void;
}) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <Button
                    variant="outline"
                    size="icon-sm"
                    aria-label={label}
                    disabled={disabled}
                    onClick={onClick}
                >
                    <Icon aria-hidden="true" />
                </Button>
            </TooltipTrigger>
            <TooltipContent>{label}</TooltipContent>
        </Tooltip>
    );
}

export function JobLogsSection({ job, anchor }: { job: JobInfo; anchor?: string }) {
    const entries = useJobEvents(job.id);
    const box = useRef<HTMLDivElement>(null);
    const live = isActiveJob(job);
    const pinned = useOpenAtEnd(box, entries.length, !live);
    const settling = useRef<(() => void) | null>(null);
    useEffect(() => () => settling.current?.(), []);
    const toStart = () => {
        const log = logOf(box);
        if (log) {
            settling.current?.();
            settling.current = null;
            pinned.current = false;
            log.scrollTop = 0;
        }
    };
    const toEnd = () => {
        const log = logOf(box);
        if (log) {
            settling.current?.();
            pinned.current = true;
            settling.current = settleAtEnd(log, () => pinned.current);
        }
    };
    return (
        <PanelSection
            icon={IconLogs}
            anchor={anchor}
            title="Logs"
            tip={`What job #${job.id} printed, newest at the bottom.`}
            actions={
                <>
                    <JumpButton
                        icon={IconArrowBarToUp}
                        label="Jump to the first line"
                        disabled={entries.length === 0}
                        onClick={toStart}
                    />
                    <JumpButton
                        icon={IconArrowBarToDown}
                        label="Jump to the last line"
                        disabled={entries.length === 0}
                        onClick={toEnd}
                    />
                </>
            }
            bare
        >
            <div ref={box} className="min-w-0">
                <LogViewer
                    entries={entries}
                    live={live}
                    quietSource="library"
                    quietLabel="Show library output"
                    fileName={`job-${job.id}.log`}
                    label={`Log of job ${job.id}`}
                    empty={live ? "Waiting for output." : "No output recorded."}
                    maxHeight="28rem"
                />
            </div>
        </PanelSection>
    );
}
