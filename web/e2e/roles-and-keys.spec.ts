import { expect, test } from "@playwright/test";
import { demoBase, signedInAdmin } from "./admin";

const VIEWER = { email: "viewer@example.com", password: "a viewer's own long passphrase" };
const MODEL = { name: "Roles check", preset: "classify", dataset: "demo-travel-intents" };

test("a viewer sees no build actions, and a key with MCP access shows how to connect an agent", async ({
    page,
    browser,
    baseURL,
}) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: { base_model: base, ...MODEL },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;

    await test.step("an admin sees how to add, train and deploy", async () => {
        await page.goto("/models");
        await expect(page.getByRole("link", { name: "Add model" })).toBeVisible();
        await page.goto(`/models/${slug}`);
        await expect(page.getByRole("heading", { name: MODEL.name, level: 1 })).toBeVisible();
        await expect(page.getByRole("button", { name: /^Train/ }).first()).toBeVisible();
        await expect(page.getByRole("button", { name: /^Deploy/ }).first()).toBeVisible();
    });

    await test.step("a viewer sees the models but no way to build or deploy them", async () => {
        const invited = await page.request.post("/api/accounts", {
            headers,
            data: { email: VIEWER.email, role: "viewer" },
        });
        expect(invited.ok(), await invited.text()).toBeTruthy();
        const link = new URL((await invited.json()).path, baseURL);
        const token = new URLSearchParams(link.hash.slice(1)).get("token");
        const context = await browser.newContext({ baseURL });
        const reset = await context.request.post("/api/auth/reset", {
            data: { token, password: VIEWER.password },
        });
        expect(reset.ok(), await reset.text()).toBeTruthy();
        const viewer = await context.newPage();
        await viewer.goto("/models");
        await expect(viewer.getByRole("heading", { name: "Models", level: 1 })).toBeVisible();
        await expect(viewer.getByRole("link", { name: MODEL.name }).first()).toBeVisible();
        await expect(viewer.getByRole("link", { name: "Add model" })).toHaveCount(0);
        await viewer.goto(`/models/${slug}`);
        await expect(viewer.getByRole("heading", { name: MODEL.name, level: 1 })).toBeVisible();
        await expect(viewer.getByRole("button", { name: /^Train/ })).toHaveCount(0);
        await expect(viewer.getByRole("button", { name: /^Deploy/ })).toHaveCount(0);
        await context.close();
    });

    await test.step("an admin's key with MCP access shows how to connect an agent", async () => {
        await page.goto("/api-keys");
        await page.getByRole("button", { name: "Create key" }).first().click();
        const dialog = page.getByRole("dialog");
        await dialog.getByLabel("Name").fill("Agent key");
        await dialog.getByRole("radio", { name: /All models/ }).click();
        await dialog.locator("#key-access").click();
        await page.getByRole("option", { name: "Builder" }).click();
        await dialog.getByRole("button", { name: "Create key" }).click();
        const secret = page.getByRole("dialog", { name: "Copy your key now" });
        await expect(secret).toBeVisible();
        await expect(secret.getByText("Connect an agent")).toBeVisible();
    });
});
