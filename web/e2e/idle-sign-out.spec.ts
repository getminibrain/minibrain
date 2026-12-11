import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";

const HOME = { name: "Home", level: 1 } as const;
const PERSON = { email: "idle-viewer@example.com", password: "a viewer who walks away" };
const KEEP_ADMIN_MS = 20_000;

test("a page left open reaches the idle timeout, after asking a minute before", async ({
    browser,
    request,
    baseURL,
}) => {
    test.setTimeout(300_000);
    const headers = await signedInAdmin(request);
    const keepAdmin = setInterval(() => void request.get("/api/auth/session"), KEEP_ADMIN_MS);
    const context = await browser.newContext({ baseURL });
    try {
        const shortened = await request.put("/api/policies/session_idle_minutes", {
            headers,
            data: { value: 1 },
        });
        expect(shortened.ok(), await shortened.text()).toBeTruthy();
        const invited = await request.post("/api/accounts", {
            headers,
            data: { email: PERSON.email, role: "viewer" },
        });
        expect(invited.ok(), await invited.text()).toBeTruthy();
        const link = new URL((await invited.json()).path, baseURL);
        const token = new URLSearchParams(link.hash.slice(1)).get("token");
        const reset = await context.request.post("/api/auth/reset", {
            data: { token, password: PERSON.password },
        });
        expect(reset.ok(), await reset.text()).toBeTruthy();
        const page = await context.newPage();
        await page.goto("/");
        await expect(page.getByRole("heading", HOME)).toBeVisible();
        const warning = page.getByRole("dialog", { name: "Still there?" });
        await expect(warning).toBeVisible({ timeout: 90_000 });
        await warning.getByRole("button", { name: "Stay signed in" }).click();
        await expect(warning).toBeHidden();
        await expect(page.getByRole("heading", HOME)).toBeVisible();
        await expect(
            page.getByText("You were signed out after 1 minute without activity."),
        ).toBeVisible({ timeout: 180_000 });
    } finally {
        await context.close();
        const restored = await request.put("/api/policies/session_idle_minutes", {
            headers,
            data: { value: 480 },
        });
        clearInterval(keepAdmin);
        expect(restored.ok(), await restored.text()).toBeTruthy();
    }
});
