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
