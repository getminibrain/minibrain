import { useRouter, useRouterState } from "@tanstack/react-router";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";

const KEYS = [
    "q",
    "type",
    "availability",
    "deployment",
    "attention",
    "state",
    "kind",
    "base",
    "task",
    "provider",
    "fits",
    "access",
    "tier",
    "format",
    "pool",
    "support",
    "licence",
    "use",
    "latest",
    "selected",
    "sort",
] as const;

export type ModelsSearchKey = (typeof KEYS)[number];
export type ModelsSearch = Partial<Record<ModelsSearchKey, string>>;

type ModelsPath = "/models" | "/discover";

const PAGE_KEYS: Record<ModelsPath, readonly ModelsSearchKey[]> = {
    "/models": ["q", "state", "kind", "base", "sort"],
    "/discover": [
        "q",
        "task",
        "provider",
        "fits",
        "access",
        "tier",
        "format",
        "pool",
        "support",
        "licence",
        "use",
        "latest",
        "selected",
        "sort",
    ],
};

function storageKey(path: ModelsPath): string {
    return `minibrain${path.replace("/", ".")}.search`;
}

function readModelsSearch(search: unknown, path?: ModelsPath): ModelsSearch {
    const source = (search ?? {}) as Record<string, unknown>;
    const found: ModelsSearch = {};
    for (const key of path ? PAGE_KEYS[path] : KEYS) {
        const value = source[key];
        if (value !== undefined && value !== null && String(value) !== "") {
            found[key] = String(value);
        }
    }
    return found;
}

export function searchString(search: ModelsSearch): string {
    const params = new URLSearchParams();
    for (const key of KEYS) {
        const value = search[key];
        if (value) {
            params.set(key, value);
        }
    }
    const text = params.toString();
    return text ? `?${text}` : "";
}

function remember(path: ModelsPath, search: ModelsSearch): void {
    try {
        window.sessionStorage.setItem(storageKey(path), searchString(search));
    } catch {
        return;
    }
}

export function modelsHref(): string {
    return `/models${remembered("/models")}`;
}

export function discoverListHref(patch: ModelsSearch = {}): string {
    const saved = Object.fromEntries(new URLSearchParams(remembered("/discover")));
    return `/discover${searchString(readModelsSearch({ ...saved, ...patch }, "/discover"))}`;
}

export function discoverModelHref(id: string, search: ModelsSearch = {}): string {
    return `/discover/${encodeURIComponent(id)}${searchString(readModelsSearch(search, "/discover"))}`;
}

function remembered(path: ModelsPath): string {
    try {
        const stored = window.sessionStorage.getItem(storageKey(path)) ?? "";
        return searchString(
            readModelsSearch(Object.fromEntries(new URLSearchParams(stored)), path),
        );
    } catch {
        return "";
    }
}

export function useModelsSearch(path: ModelsPath) {
    const router = useRouter();
    const raw = useRouterState({
        select: (state) => searchString(readModelsSearch(state.location.search, path)),
    });
    const pathname = useRouterState({ select: (state) => state.location.pathname });
    useEffect(() => {
        const saved = remembered(path);
        if (pathname === path && !raw && saved) {
            router.history.replace(`${path}${saved}`);
        }
    }, [pathname, raw, router, path]);
    const search = useMemo(
        () => readModelsSearch(Object.fromEntries(new URLSearchParams(raw)), path),
        [raw, path],
    );
    const current = useRef(search);
    useLayoutEffect(() => {
        current.current = search;
    });
    const update = useCallback(
        (patch: ModelsSearch) => {
            const next = readModelsSearch({ ...current.current, ...patch }, path);
            current.current = next;
            remember(path, next);
            router.history.replace(`${path}${searchString(next)}`);
        },
        [router, path],
    );
    return { search, update };
}
