export const PRODUCT_NAME = "minibrain";

export const MAKER_NAME = "Offbeat Port";

export const MARK_TILES = { light: "#a6d900", dark: "#bcf600" } as const;

export type MarkTheme = keyof typeof MARK_TILES;

export const MARK_GLYPH = "#1b1c1d";

export const MARK_BRAIN = [
    "M32 18.81A7.49 7.49 0 0 0 18.12 23.35A1.7 1.7 0 0 1 17.02 25.09A7.92 7.92 0 0 0 16.83 39.85",
    "A1.7 1.7 0 0 1 17.89 41.52A7.28 7.28 0 0 0 32 44.38Z",
    "M32 18.81A7.49 7.49 0 0 1 45.88 23.35A1.7 1.7 0 0 0 46.98 25.09A7.92 7.92 0 0 1 47.17 39.85",
    "A1.7 1.7 0 0 0 46.11 41.52A7.28 7.28 0 0 1 32 44.38Z",
].join("");

export const MARK_BOLT = "M36.8 6L29.2 32.5H34.8L27.2 58";

export const MARK_BOLT_WIDTH = 5.4;

export const MARK_GLYPH_TRANSFORM = "translate(32 32) scale(1.06) translate(-32 -31.6)";

function markSvg(tile: string, style = ""): string {
    return [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">',
        style,
        `<circle class="tile" cx="32" cy="32" r="32" fill="${tile}"/>`,
        `<g transform="${MARK_GLYPH_TRANSFORM}">`,
        '<mask id="bolt" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">',
        '<rect width="64" height="64" fill="#fff"/>',
        `<path d="${MARK_BOLT}" fill="none" stroke="#000" stroke-width="${MARK_BOLT_WIDTH}" stroke-linejoin="miter" stroke-miterlimit="12"/>`,
        "</mask>",
        `<path d="${MARK_BRAIN}" fill="${MARK_GLYPH}" mask="url(#bolt)"/>`,
        "</g>",
        "</svg>",
    ].join("");
}

function dataUrl(svg: string): string {
    return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

export function installFavicon(): void {
    const style = `<style>@media (prefers-color-scheme: dark){.tile{fill:${MARK_TILES.dark}}}</style>`;
    const link =
        document.querySelector<HTMLLinkElement>('link[rel="icon"]') ??
        document.createElement("link");
    link.rel = "icon";
    link.type = "image/svg+xml";
    link.href = dataUrl(markSvg(MARK_TILES.light, style));
    document.head.append(link);
}
