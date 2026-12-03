type CursorPage = { next_cursor?: string | null };

export const CURSOR_PAGES = {
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last: CursorPage) => last.next_cursor ?? undefined,
};

type Pages = {
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    fetchNextPage: () => unknown;
};

export function morePages(pages: Pages) {
    return {
        hasMore: pages.hasNextPage,
        loadingMore: pages.isFetchingNextPage,
        loadMore: () => {
            if (!pages.isFetchingNextPage) {
                pages.fetchNextPage();
            }
        },
    };
}

export function listOrUndefined<T>(values: T[] | undefined): T[] | undefined {
    return values && values.length > 0 ? values : undefined;
}

export function uniqueById<T extends { id: number }>(rows: T[]): T[] {
    const seen = new Set<number>();
    return rows.filter((row) => !seen.has(row.id) && seen.add(row.id));
}
