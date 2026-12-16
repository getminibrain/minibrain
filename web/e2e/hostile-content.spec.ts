import { expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";
import { guardBrowser } from "./browserGuard";

const RUN = "window.__hostileRan=true";
const MARKUP = `<img src=x onerror="${RUN}"><svg onload="${RUN}"></svg><script>${RUN}</script>`;
const LINKS = `[plain](javascript:${RUN}) [page](data:text/html,<script>${RUN}</script>) [file](file:///etc/passwd) [vb](vbscript:msgbox)`;
const SAFE_HREF = /^(https?:|mailto:|\/|#)/;

test("names, descriptions and model answers render as text, never as markup or script, and no secret lands in browser storage", async ({
    page,
    baseURL,
}) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    await demoData(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: {
            base_model: base,
            name: `Hostile ${MARKUP}`.slice(0, 80),
            description: `${MARKUP} ${LINKS}`.slice(0, 280),
            preset: "classify",
            dataset: "demo-travel-intents",
        },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    const key = await page.request.post("/api/keys", {
        headers,
        data: { name: `Key ${MARKUP}`.slice(0, 60), models: [{ kind: "custom", key: slug }] },
    });
    expect(key.ok(), await key.text()).toBeTruthy();
    const secret: string = (await key.json()).secret;
    const person = await page.request.post("/api/accounts", {
        headers,
        data: { email: "hostile-name@example.com", name: MARKUP.slice(0, 60), role: "viewer" },
    });
    expect(person.ok(), await person.text()).toBeTruthy();

    const guarded = await guardBrowser(page, new URL(baseURL ?? "").origin);
    const problems: string[] = [];
    for (const path of [
        "/",
        "/models",
        `/models/${slug}`,
        `/models/${slug}/settings`,
        "/api-keys",
        "/settings/accounts",
        "/settings/audit",
    ]) {
        await test.step(path, async () => {
            await page.goto(path);
            await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
            await expect(
                page.locator("body img[src='x'], body svg[onload], body script"),
            ).toHaveCount(0);
            problems.push(...(await guarded()));
        });
    }

    await test.step("a model answer with markup and script links", async () => {
        await page.goto(`/playground?model=${encodeURIComponent(base)}`);
        const box = page.getByPlaceholder("Type a message");
        await box.fill(`${MARKUP} ${LINKS}`);
        await box.press("Enter");
        const answer = page.getByText(/^Answer to: /).last();
        await expect(answer).toBeVisible();
        await expect(answer).toContainText("<img src=x");
        const hrefs = await page
            .locator("body a")
            .evaluateAll((links) => links.map((link) => link.getAttribute("href") ?? ""));
        expect(hrefs.filter((href) => !SAFE_HREF.test(href))).toEqual([]);
        await expect(page.locator("body img[src='x'], body svg[onload], body script")).toHaveCount(
            0,
        );
        problems.push(...(await guarded()));
    });

    const stored = await page.evaluate(() =>
        JSON.stringify([{ ...window.localStorage }, { ...window.sessionStorage }]),
    );
    expect([stored.includes(secret), stored.includes(headers["x-csrf-token"])]).toEqual([
        false,
        false,
    ]);
    expect(problems).toEqual([]);
});
