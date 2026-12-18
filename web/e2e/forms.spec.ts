import { expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";
import { expectProblems, noPosts } from "./forms";

test("an empty sign-in form shows the kit's errors, not the browser's", async ({
    page,
    browser,
    baseURL,
}) => {
    await signedInAdmin(page.request);
    const context = await browser.newContext({ baseURL });
    const visitor = await context.newPage();
    await visitor.goto("/");
    const sent = noPosts(visitor, "/api/auth/login");
    await visitor.getByRole("button", { name: "Sign in", exact: true }).click();
    await expectProblems(visitor, ["Enter your email", "Enter your password"]);
    await expect(visitor.getByLabel("Email")).toBeFocused();
    await visitor.getByLabel("Email").fill("someone");
    await expectProblems(visitor, ["Enter an email like name@example.com"]);
    await expect(visitor.getByText("Enter your email", { exact: true })).toHaveCount(0);
    expect(sent()).toBe(0);
    await context.close();
});

test("inviting with no email says to enter one", async ({ page }) => {
    await signedInAdmin(page.request);
    await page.goto("/settings/accounts");
    await page.getByRole("button", { name: "Invite person" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Invite person" });
    const sent = noPosts(page, "/api/accounts");
    await dialog.getByRole("button", { name: "Invite" }).click();
    await expectProblems(dialog, ["Enter their email"]);
    await expect(dialog.getByLabel("Email")).toBeFocused();
    expect(sent()).toBe(0);
});

test("the train page shows a long fit error whole, not cut at two lines", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    await demoData(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: {
            base_model: base,
            name: "Fit message",
            preset: "classify",
            dataset: "demo-travel-intents",
        },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    const tail =
        "Change the settings back to the defaults, or use a smaller base or a machine with more memory.";
    const detail = `Qwen3 0.6B does not fit for training on aarch64, 4 cores in pool local: ${"the smallest plan needs more memory than this machine has, even after headroom. ".repeat(6)}${tail}`;
    await page.route(`**/api/models/${slug}/training-plan**`, (route) =>
        route.fulfill({ status: 409, json: { detail } }),
    );
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/models/${slug}/train`);
    const status = page.locator("p[aria-live=polite]", { hasText: tail }).first();
    await expect(status).toBeVisible();
    await expect(status).toHaveText(detail);
    const clipped = await status.evaluate((node) => node.scrollHeight > node.clientHeight + 1);
    expect(clipped).toBe(false);
});

test("the train page marks a plan on several GPUs as beta", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    await demoData(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: {
            base_model: base,
            name: "Sharded plan",
            preset: "classify",
            dataset: "demo-travel-intents",
        },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    await page.route(`**/api/models/${slug}/training-plan**`, async (route) => {
        const plan = await (await route.fetch()).json();
        const sharded = (option: Record<string, unknown>) => ({ ...option, devices: 2 });
        await route.fulfill({
            json: {
                ...plan,
                chosen: plan.chosen && sharded(plan.chosen),
                options: plan.options.map(sharded),
            },
        });
    });
    await page.goto(`/models/${slug}/train`);
    await expect(page.getByText("Trains on 2 GPUs, sharded with FSDP. Beta:")).toBeVisible();
    await page.unrouteAll({ behavior: "ignoreErrors" });
});
