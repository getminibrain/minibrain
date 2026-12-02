export function placeOf(document: string, page?: number | null): string {
    return page ? `${document}, p. ${page}` : document;
}
