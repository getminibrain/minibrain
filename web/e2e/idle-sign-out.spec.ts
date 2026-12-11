import { expect, test } from "@playwright/test";
import { ADMIN, signedInAdmin } from "./admin";

const HOME = { name: "Home", level: 1 } as const;

test("a page left open reaches the idle timeout, after asking a minute before", async ({
    browser,
    request,
}) => {
    test.setTimeout(300_000);
    const headers = await signedInAdmin(request);
    const shortened = await request.put("/api/policies/session_idle_minutes", {
        headers,
        data: { value: 1 },
    });
    expect(shortened.ok(), await shortened.text()).toBeTruthy();
    const context = await browser.newContext();
    try {
        const page = await context.newPage();
        expect((await page.request.post("/api/auth/login", { data: ADMIN })).ok()).toBeTruthy();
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
        const again = await signedInAdmin(request);
        const restored = await request.put("/api/policies/session_idle_minutes", {
            headers: again,
            data: { value: 480 },
        });
        expect(restored.ok(), await restored.text()).toBeTruthy();
    }
});
