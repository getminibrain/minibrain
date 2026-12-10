import { expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const VIEWER = { email: "viewer@example.com", password: "a viewer's own long passphrase" };
const BUILDER = { email: "builder@example.com", password: "a builder's own long passphrase" };
const MODEL = { name: "Roles check", preset: "classify", dataset: "demo-travel-intents" };

const AGENTS = [
    "Claude Code",
    "Claude Desktop",
    "Cursor",
    "VS Code",
    "Windsurf",
    "Codex CLI",
    "Gemini CLI",
    "Zed",
    "Goose",
];

test("a viewer sees no build actions, and a key with MCP access shows how to connect an agent", async ({
    page,
    browser,
    baseURL,
}) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    await demoData(page.request, headers);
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
        await dialog.getByRole("textbox", { name: "Name" }).fill("Agent key");
        await dialog.getByRole("radio", { name: /All models/ }).click();
        await dialog.locator("#key-access").click();
        await page.getByRole("option", { name: "Builder" }).click();
        await dialog.getByRole("button", { name: "Create key" }).click();
        const connect = page.getByRole("dialog", { name: "Connect with Agent key" });
        await expect(connect.getByRole("tab", { name: "Agent (MCP)" })).toHaveAttribute(
            "aria-selected",
            "true",
        );
        const secret = (await connect.getByText(/^mb_\S+$/).textContent()) ?? "";
        expect(secret).toMatch(/^mb_/);
        await expect(connect.locator("pre").first()).toContainText(secret);
        await connect.getByRole("combobox", { name: "Agent" }).click();
        for (const agent of AGENTS) {
            await expect(page.getByRole("option", { name: agent })).toBeVisible();
        }
        await page.getByRole("option", { name: "VS Code" }).click();
        await expect(connect.getByText(".vscode/mcp.json")).toBeVisible();
        await expect(connect.getByRole("button", { name: "Connect" })).toHaveCount(0);
        await connect.getByRole("button", { name: "Done" }).click();
        await expect(connect).toBeHidden();
    });

    await test.step("Connect an agent makes a Builder key for the picked agent in one click", async () => {
        await page.goto("/api-keys");
        await page.getByRole("button", { name: "Connect an agent" }).click();
        const connect = page.getByRole("dialog", { name: "Connect an agent" });
        await expect(connect.getByRole("tab", { name: "Agent (MCP)" })).toHaveAttribute(
            "aria-selected",
            "true",
        );
        await expect(connect.locator("pre").first()).toContainText("YOUR_KEY");
        await connect.getByRole("button", { name: "Create a key for Claude Code" }).click();
        const secret = (await connect.getByText(/^mb_\S+$/).textContent()) ?? "";
        expect(secret).toMatch(/^mb_/);
        await expect(connect.locator("pre").first()).toContainText(secret);
        await expect(connect.getByRole("button", { name: /^Create a key for/ })).toHaveCount(0);
        await connect.getByRole("button", { name: "Done" }).click();
        const keys = await page.request.get("/api/keys", { headers });
        const made = (await keys.json()).find((key: { name: string }) =>
            key.name.startsWith("claude-code"),
        );
        expect(made).toMatchObject({ all_models: true, role: "builder" });
    });

    await test.step("a builder's agent key for all models lasts 90 days at most", async () => {
        const invited = await page.request.post("/api/accounts", {
            headers,
            data: { email: BUILDER.email, role: "builder" },
        });
        expect(invited.ok(), await invited.text()).toBeTruthy();
        const link = new URL((await invited.json()).path, baseURL);
        const token = new URLSearchParams(link.hash.slice(1)).get("token");
        const context = await browser.newContext({ baseURL });
        const reset = await context.request.post("/api/auth/reset", {
            data: { token, password: BUILDER.password },
        });
        expect(reset.ok(), await reset.text()).toBeTruthy();
        const builder = await context.newPage();
        await builder.goto("/api-keys");
        await builder.getByRole("button", { name: "Create key" }).first().click();
        const dialog = builder.getByRole("dialog");
        await dialog.getByRole("textbox", { name: "Name" }).fill("Builder agent");
        await expect(dialog.getByRole("radio", { name: /All models/ })).toBeChecked();
        await dialog.locator("#key-access").click();
        await builder.getByRole("option", { name: "Builder" }).click();
        await expect(dialog.locator("#key-expiry")).toContainText("90 days · the most allowed");
        await dialog.getByRole("button", { name: "Create key" }).click();
        await expect(
            builder.getByRole("dialog", { name: "Connect with Builder agent" }),
        ).toBeVisible();
        await context.close();
    });
});
