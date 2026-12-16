import { useEffect, useRef } from "react";

type Resettable = { reset: () => void };

export function useResetWhenOpened(opened: unknown, ...mutations: Resettable[]): void {
    const was = useRef(opened);
    useEffect(() => {
        if (opened && opened !== was.current) {
            for (const mutation of mutations) {
                mutation.reset();
            }
        }
        was.current = opened;
    });
}
