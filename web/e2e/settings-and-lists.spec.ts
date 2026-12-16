import { expect, test } from "@playwright/test";
import { ADMIN, signedInAdmin } from "./admin";

const FILTERED_LISTS = [
    { path: "/jobs", noun: /jobs?/ },
    { path: "/training", noun: /runs?/ },
    { path: "/evaluations", noun: /models?/ },
    { path: "/feedback", noun: /rows?/ },
    { path: "/monitor/requests", noun: /requests?/ },
    { path: "/api-keys", noun: /keys?/ },
    { path: "/discover", noun: /models?/ },
    { path: "/settings/audit", noun: /events?/ },
    { path: "/settings/accounts", noun: /(person|people)/ },
];

test("the user menu names who is signed in and its Settings opens Profile", async ({ page }) => {
    await signedInAdmin(page.request);
    await page.goto("/");
    await page.getByRole("button", { name: ADMIN.email }).click();
    const menu = page.getByRole("menu");
    const header = menu.locator("[data-slot=account-menu-header]");
    await expect(header).toContainText(ADMIN.email);
    await expect(header.getByText("Admin", { exact: true })).toBeVisible();
    await menu.getByRole("menuitem", { name: "Settings" }).click();
    await expect(page).toHaveURL(/\/settings\/profile$/);
    await expect(page.getByRole("heading", { name: "Profile", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sessions" })).toBeVisible();
    const sidebar = page.locator("aside");
    const links = sidebar.getByRole("link");
    const profile = await links.filter({ hasText: /^Profile$/ }).boundingBox();
    const preferences = await links.filter({ hasText: /^Preferences$/ }).boundingBox();
    const accounts = await links.filter({ hasText: /^Accounts$/ }).boundingBox();
    const connections = await links.filter({ hasText: /^Connections$/ }).boundingBox();
    const compute = await links.filter({ hasText: /^Compute$/ }).boundingBox();
    const storage = await links.filter({ hasText: /^Storage$/ }).boundingBox();
    const network = await links.filter({ hasText: /^Network$/ }).boundingBox();
    const ys = [profile, preferences, accounts, connections, compute, storage, network].map(
        (box) => box?.y ?? 0,
    );
    expect(ys).toEqual([...ys].sort((left, right) => left - right));
    for (const group of ["Your account", "Access", "Models and data", "Install", "Security"]) {
        await expect(sidebar.getByText(group, { exact: true }).first()).toBeVisible();
    }
});

test("Preferences holds the notifications in one section, grouped by building, running and the install", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    await page.goto("/settings/preferences#install-notifications");
    const notifications = page.locator("section#notifications");
    await expect(notifications.getByRole("group", { name: "The install" })).toBeInViewport();
    await expect(page.getByRole("heading", { name: "Appearance" })).toBeVisible();
    await expect(notifications.getByRole("heading", { name: "Notifications" })).toBeVisible();
    const groups = {
        Building: ["Your training runs", "Your evaluations", "Review queue"],
        Running: ["Your deploys", "Model problems", "API keys"],
        "The install": ["Platform health", "Your exports and downloads", "Updates"],
    };
    for (const [title, rows] of Object.entries(groups)) {
        const group = notifications.getByRole("group", { name: title, exact: true });
        for (const row of rows) {
            await expect(group.getByRole("switch", { name: row })).toBeVisible();
        }
    }
    await expect(page.locator("section").filter({ has: page.getByRole("switch") })).toHaveCount(1);
});

test("old settings links land on the page and section that replaced them", async ({ page }) => {
    await signedInAdmin(page.request);
    await page.goto("/settings/security#data-folders");
    await expect(page).toHaveURL(/\/settings\/data#data-folders$/);
    await expect(page.getByRole("heading", { name: "Server folders" })).toBeVisible();
    await page.goto("/settings/security#reference-models");
    await expect(page).toHaveURL(/\/settings\/reference-models#reference-models$/);
    await page.goto("/settings/security");
    await expect(page).toHaveURL(/\/settings\/network$/);
    await expect(page.getByRole("heading", { name: "Network", level: 1 })).toBeVisible();
    await page.goto("/settings/account#notifications");
    await expect(page).toHaveURL(/\/settings\/preferences#notifications$/);
    await page.goto("/settings/account");
    await expect(page).toHaveURL(/\/settings\/profile$/);
    await page.goto("/settings/sessions#sessions");
    await expect(page).toHaveURL(/\/settings\/profile#sessions$/);
    await page.goto("/settings/sessions");
    await expect(page).toHaveURL(/\/settings\/profile$/);
    await page.goto("/settings/notifications");
    await expect(page).toHaveURL(/\/settings\/preferences#notifications$/);
    await page.goto("/settings/appearance");
    await expect(page).toHaveURL(/\/settings\/preferences$/);
    await page.goto("/settings#compute-prices");
    await expect(page).toHaveURL(/\/settings\/compute#compute-prices$/);
    await page.goto("/settings#install-name");
    await expect(page).toHaveURL(/\/settings\/install#install-name$/);
    await expect(page.getByRole("heading", { name: "Sign-in page" })).toBeVisible();
    await page.goto("/settings");
    await expect(page).toHaveURL(/\/settings\/compute$/);
    await expect(page.getByRole("heading", { name: "Compute", level: 1 })).toBeVisible();
});

test("a builder's settings hold their account and read-only connections and reference models", async ({
    page,
    browser,
    baseURL,
}) => {
    const headers = await signedInAdmin(page.request);
    const email = `builder-${Date.now()}@example.com`;
    const invited = await page.request.post("/api/accounts", {
        headers,
        data: { email, role: "builder" },
    });
    expect(invited.ok(), await invited.text()).toBeTruthy();
    const link = new URL((await invited.json()).path, baseURL);
    const token = new URLSearchParams(link.hash.slice(1)).get("token");
    const context = await browser.newContext({ baseURL });
    const reset = await context.request.post("/api/auth/reset", {
        data: { token, password: "a builder's own long passphrase" },
    });
    expect(reset.ok(), await reset.text()).toBeTruthy();
    const builder = await context.newPage();
    await builder.goto("/settings/profile");
    const sidebar = builder.locator("aside");
    for (const shown of ["Profile", "Preferences", "Connections", "Reference models"]) {
        await expect(sidebar.getByRole("link", { name: shown, exact: true })).toBeVisible();
    }
    for (const hidden of ["Compute", "This install", "Network", "Data", "Accounts", "Models"]) {
        await expect(sidebar.getByRole("link", { name: hidden, exact: true })).toHaveCount(0);
    }
    await builder.goto("/settings/preferences");
    await expect(builder.getByRole("switch", { name: "Your training runs" })).toBeVisible();
    await expect(builder.getByRole("switch", { name: "Platform health" })).toHaveCount(0);
    await builder.goto("/settings");
    await expect(builder).toHaveURL(/\/settings\/profile$/);
    await builder.goto("/settings/connections");
    await expect(builder.getByRole("heading", { name: "Connections", level: 1 })).toBeVisible();
    await expect(builder.getByRole("button", { name: "Add connection" })).toHaveCount(0);
    await builder.goto("/settings/reference-models");
    await expect(
        builder.getByRole("heading", { name: "Upstream routes", exact: true }),
    ).toBeVisible();
    await expect(builder.getByRole("heading", { name: "Policy" })).toHaveCount(0);
    await expect(builder.getByRole("button", { name: "Add reference model" })).toHaveCount(0);
    await context.close();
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
    await page.goto("/settings/observability");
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
    const invite = await page.getByRole("button", { name: "Invite person" }).boundingBox();
    const title = await page.getByRole("heading", { name: "Accounts", level: 1 }).boundingBox();
    const table = await page.locator("[data-slot=data-grid]").boundingBox();
    expect(table?.x ?? 0).toBeLessThan(title?.x ?? 0);
    expect(Math.round((table?.x ?? 0) + (table?.width ?? 0))).toBe(
        Math.round((invite?.x ?? 0) + (invite?.width ?? 0)),
    );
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
