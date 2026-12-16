const STORAGE_KEY = "minibrain.lastAppPage";
const TOKEN = "token";

let lastAppPage: string | null = null;

export function withoutToken(href: string): string {
    const url = new URL(href, window.location.origin);
    url.searchParams.delete(TOKEN);
    if (new URLSearchParams(url.hash.replace(/^#/, "")).has(TOKEN)) {
        url.hash = "";
    }
    return url.pathname + url.search + url.hash;
}

export function rememberAppPage(href: string): void {
    lastAppPage = withoutToken(href);
    try {
        window.sessionStorage.setItem(STORAGE_KEY, lastAppPage);
    } catch {
        return;
    }
}

export function appPageToReturnTo(): string {
    if (lastAppPage) {
        return lastAppPage;
    }
    try {
        return window.sessionStorage.getItem(STORAGE_KEY) ?? "/";
    } catch {
        return "/";
    }
}
