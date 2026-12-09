import { expect, test } from "@playwright/test";
import { ADMIN, signedInAdmin } from "./admin";

const FILTERED_LISTS = [
    { path: "/jobs", noun: /jobs?/ },
    { path: "/training", noun: /runs?/ },
    { path: "/evaluations", noun: /models?/ },
    { path: "/feedback", noun: /items?/ },
    { path: "/monitor/requests", noun: /requests?/ },
    { path: "/api-keys", noun: /keys?/ },
    { path: "/discover", noun: /models?/ },
    { path: "/settings/audit", noun: /events?/ },
    { path: "/settings/accounts", noun: /(person|people)/ },
];

test("the user menu names who is signed in and its Settings opens Your account", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    await page.goto("/");
    await page.getByRole("button", { name: ADMIN.email }).click();
    const menu = page.getByRole("menu");
    const header = menu.locator("[data-slot=account-menu-header]");
    await expect(header).toContainText(ADMIN.email);
    await expect(header.getByText("Admin", { exact: true })).toBeVisible();
    await menu.getByRole("menuitem", { name: "Settings" }).click();
    await expect(page).toHaveURL(/\/settings\/account$/);
    await expect(page.getByRole("heading", { name: "Your account", level: 1 })).toBeVisible();
    const sidebar = page.locator("aside");
    const account = await sidebar.getByRole("link", { name: "Your account" }).boundingBox();
    const general = await sidebar.getByRole("link", { name: "General" }).boundingBox();
    expect(account?.y ?? 0).toBeLessThan(general?.y ?? 0);
    await expect(sidebar.getByText("Admin", { exact: true }).first()).toBeVisible();
});

test("every filtered list says how many rows its filters keep", async ({ page }) => {
    await signedInAdmin(page.request);
    for (const list of FILTERED_LISTS) {
        await test.step(list.path, async () => {
            await page.goto(list.path);
            const count = page.locator("[data-slot=filter-count]");
            await expect(count).toHaveText(new RegExp(`^[\\d,]+ of [\\d,]+ ${list.noun.source}$`));
        });
    }
});

test("a settings row shows its actions on hover and on keyboard focus", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const name = `warehouse-${Date.now()}`;
    const made = await page.request.post("/api/connections", {
        headers,
        data: {
            name,
            kind: "postgres",
            host: "db.internal",
            port: 5432,
            database: "sales",
            user: "reader",
            secret: "unused",
        },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    await page.goto("/settings/connections");
    const row = page.getByRole("listitem").filter({ hasText: name });
    const actions = row.locator("[data-slot=row-actions]");
    await expect(actions).toHaveCSS("opacity", "0");
    await row.hover();
    await expect(actions).toHaveCSS("opacity", "1");
    await page.mouse.move(0, 0);
    await expect(actions).toHaveCSS("opacity", "0");
    const edit = row.getByRole("button", { name: `Edit ${name}` });
    await edit.focus();
    await expect(actions).toHaveCSS("opacity", "1");
    await edit.hover();
    await expect(page.locator("[data-slot=tooltip-content]")).toHaveText(`Edit ${name}`);
});

test("usage statistics show the last send in a dialog, not on the page", async ({ page }) => {
    await signedInAdmin(page.request);
    const payload = { install: "0b5c", version: "0.2.0", models: "1-9" };
    await page.route("**/api/system/install", async (route) => {
        const info = await (await route.fetch()).json();
        const sent = new Date(Date.now() - 3_600_000).toISOString();
        await route.fulfill({
            json: { ...info, usage: { ...info.usage, sent_at: sent, delivered: true, payload } },
        });
    });
    await page.goto("/settings/install");
    const section = page
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: "Usage statistics" }) });
    await expect(section.getByText("What is sent", { exact: true })).toBeVisible();
    await expect(section.getByText('"0b5c"')).toHaveCount(0);
    await section.getByRole("button", { name: "Show what is sent" }).click();
    const dialog = page.getByRole("dialog", { name: "What is sent" });
    await expect(dialog.getByText("Delivered")).toBeVisible();
    await expect(dialog.getByText("https://getminibrain.com/usage")).toBeVisible();
    await expect(dialog.getByText('"0b5c"')).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Copy the payload" })).toBeVisible();
});

test("Settings › Data says no names model is set up and downloads the recommended one", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    let asked: unknown = null;
    await page.route("**/api/settings/data/names-model", async (route) => {
        asked = route.request().postDataJSON();
        const settings = await (await page.request.get("/api/settings/data")).json();
        const job = {
            id: 1,
            model: "en_core_web_lg",
            status: "running",
            progress: 0.4,
            error: null,
        };
        await route.fulfill({ status: 202, json: { ...settings.names, job } });
    });
    await page.goto("/settings/data");
    const section = page
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: "Personal data" }) });
    await expect(section.getByText("Not set up")).toBeVisible();
    await expect(section.getByText(/names and places are not found or scrubbed/)).toBeVisible();
    await section.getByRole("button", { name: "Download" }).click();
    const dialog = page.getByRole("dialog", { name: "Download a names model" });
    const large = dialog.getByRole("radio", { name: /en_core_web_lg/ });
    await expect(large).toBeChecked();
    await expect(dialog.getByRole("radio", { name: /en_core_web_sm/ })).toBeVisible();
    await expect(dialog.getByText("Recommended")).toBeVisible();
    await dialog.getByRole("button", { name: "Download" }).click();
    await expect(dialog).toBeHidden();
    expect(asked).toEqual({ model: "en_core_web_lg" });
    await page.goto("/settings/install");
    const software = page
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: "Software" }) });
    await expect(software).toContainText("Presidio");
    await expect(software).toContainText("spaCy");
    await expect(software).toContainText("Names model");
    await expect(software.getByText("Not set up")).toBeVisible();
});

test("Accounts filters by role and status and changes many people at once", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const stamp = Date.now();
    const people = ["ana", "bo", "cid"].map((name) => `${name}-${stamp}@example.com`);
    for (const email of people) {
        const made = await page.request.post("/api/accounts", {
            headers,
            data: { email, name: email, role: "viewer" },
        });
        expect(made.ok(), await made.text()).toBeTruthy();
    }
    await page.goto("/settings/accounts");
    await page.getByLabel("Search accounts").fill(`-${stamp}@`);
    await expect(page.locator("[data-slot=filter-count]")).toHaveText(/^3 of [\d,]+ people$/);
    await page.locator('[data-slot="checkbox-select"][aria-label="Status"]').click();
    await page
        .getByRole("group", { name: "Status" })
        .getByRole("checkbox", { name: /Invited/ })
        .click();
    await page.keyboard.press("Escape");
    await expect(page.locator("[data-slot=filter-count]")).toHaveText(/^3 of /);
    const rows = page.locator("tbody tr[data-row-id]");
    await rows.nth(0).getByRole("checkbox").click();
    await rows.nth(1).getByRole("checkbox").click();
    await expect(page.getByText("2 selected")).toBeVisible();
    await page.getByRole("button", { name: "Change role" }).click();
    await page.getByRole("menuitem", { name: /^Builder/ }).click();
    await expect(page.getByText("2 accounts changed")).toBeVisible();
    await page.locator('[data-slot="checkbox-select"][aria-label="Role"]').click();
    await page
        .getByRole("group", { name: "Role" })
        .getByRole("checkbox", { name: /Builder/ })
        .click();
    await page.keyboard.press("Escape");
    await expect(page.locator("[data-slot=filter-count]")).toHaveText(/^2 of /);

    const first = (await rows.nth(0).getAttribute("aria-label")) ?? "";
    await rows.nth(0).click();
    const edit = page.getByRole("dialog", { name: first });
    await expect(edit.getByRole("radio", { name: /Builder/ })).toBeChecked();
    await edit.getByRole("radio", { name: /Viewer/ }).click();
    await edit.getByRole("button", { name: "Save" }).click();
    await expect(edit).toBeHidden();
    await expect(page.locator("[data-slot=filter-count]")).toHaveText(/^1 of /);
});
