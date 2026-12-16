import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";

const STEP = 16;

export type WidthOptions = {
    key: string;
    initial: number | null;
    min: number;
    max: number;
    edge?: "right" | "left" | "bottom";
};

function clamp(width: number, { min, max }: WidthOptions): number {
    return Math.min(max, Math.max(min, Math.round(width)));
}

function read(options: WidthOptions): number | null {
    try {
        const stored = Number(window.localStorage.getItem(options.key));
        return stored ? clamp(stored, options) : options.initial;
    } catch {
        return options.initial;
    }
}

function write(key: string, width: number | null): void {
    try {
        if (width === null) {
            window.localStorage.removeItem(key);
        } else {
            window.localStorage.setItem(key, String(width));
        }
    } catch {
        return;
    }
}

function sizeOf(element: Element | null, options: WidthOptions): number | null {
    const box = element?.getBoundingClientRect();
    if (!box) {
        return null;
    }
    return options.edge === "bottom" ? box.height : box.width;
}

function along(event: { clientX: number; clientY: number }, options: WidthOptions): number {
    return options.edge === "bottom" ? event.clientY : event.clientX;
}

const GROW_KEYS = { right: "ArrowRight", left: "ArrowLeft", bottom: "ArrowDown" };
const SHRINK_KEYS = { right: "ArrowLeft", left: "ArrowRight", bottom: "ArrowUp" };

export function useResizableWidth(options: WidthOptions) {
    const [width, setWidth] = useState(() => read(options));
    const dragging = useRef<(() => void) | null>(null);
    useEffect(() => () => dragging.current?.(), []);
    const commit = (next: number | null) => {
        const value = next === null ? null : clamp(next, options);
        setWidth(value);
        write(options.key, value);
    };
    const onPointerDown = (event: PointerEvent<HTMLButtonElement>) => {
        event.preventDefault();
        const start = along(event, options);
        const startWidth =
            sizeOf(event.currentTarget.parentElement, options) ?? width ?? options.min;
        const sign = options.edge === "left" ? -1 : 1;
        const move = (moved: globalThis.PointerEvent) =>
            setWidth(clamp(startWidth + sign * (along(moved, options) - start), options));
        const before = width;
        const detach = () => {
            window.removeEventListener("pointermove", move);
            window.removeEventListener("pointerup", stop);
            window.removeEventListener("pointercancel", cancel);
            dragging.current = null;
        };
        const stop = (ended: globalThis.PointerEvent) => {
            detach();
            commit(startWidth + sign * (along(ended, options) - start));
        };
        const cancel = () => {
            detach();
            setWidth(before);
        };
        dragging.current?.();
        dragging.current = detach;
        window.addEventListener("pointermove", move);
        window.addEventListener("pointerup", stop);
        window.addEventListener("pointercancel", cancel);
    };
    const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
        const edge = options.edge ?? "right";
        const grows = event.key === GROW_KEYS[edge];
        if (!grows && event.key !== SHRINK_KEYS[edge]) {
            return;
        }
        event.preventDefault();
        const current = sizeOf(event.currentTarget.parentElement, options) ?? width ?? options.min;
        commit(current + (grows ? STEP : -STEP));
    };
    return { width, onPointerDown, onKeyDown, reset: () => commit(options.initial) };
}
