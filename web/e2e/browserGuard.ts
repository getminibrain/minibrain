import type { Page } from "@playwright/test";

declare global {
    interface Window {
        __policyViolations?: string[];
        __hostileRan?: boolean;
    }
}

const OWN_SCHEMES = new Set(["data:", "blob:", "about:"]);
const FEATURE_PROBES = new Set(["eval"]);

export async function guardBrowser(page: Page, origin: string): Promise<() => Promise<string[]>> {
    const problems: string[] = [];
    await page.addInitScript(
        (probed: string[]) => {
            window.__policyViolations = [];
            const probes = new Set(probed);
            document.addEventListener("securitypolicyviolation", (event) => {
                if (probes.has(event.blockedURI)) {
                    return;
                }
                window.__policyViolations?.push(
                    `${event.violatedDirective} blocked ${event.blockedURI || "inline"} on ${location.pathname} from ${event.sourceFile}:${event.lineNumber}:${event.columnNumber}`,
                );
            });
        },
        [...FEATURE_PROBES],
    );
    page.on("dialog", (dialog) => {
        problems.push(`dialog on ${page.url()}: ${dialog.message()}`);
        void dialog.dismiss();
    });
    page.on("request", (request) => {
        const url = new URL(request.url());
        if (!OWN_SCHEMES.has(url.protocol) && url.origin !== origin) {
            problems.push(`request to another origin from ${page.url()}: ${request.url()}`);
        }
    });
    return async () => {
        const seen = await page.evaluate(() => ({
            violations: window.__policyViolations?.splice(0) ?? [],
            ran: window.__hostileRan === true,
        }));
        return [
            ...problems.splice(0),
            ...seen.violations,
            ...(seen.ran ? [`hostile script ran on ${page.url()}`] : []),
        ];
    };
}
