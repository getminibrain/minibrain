import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";
import { countRowRenders, rowRendersDuring } from "./renders";

test("selecting a row in Discover redraws that row alone", async ({ page }) => {
    await signedInAdmin(page.request);
    await countRowRenders(page);
    await page.goto("/discover");
    const rows = page.locator("tbody tr[data-row-id]");
    await expect(rows.nth(3)).toBeVisible();
    const total = await rows.count();
    expect(total).toBeGreaterThan(20);
    for (const index of [0, 2, 0]) {
        const row = rows.nth(index);
        const id = await row.getAttribute("data-row-id");
        const redrawn = await rowRendersDuring(page, () => row.getByRole("checkbox").click());
        expect(new Set(redrawn)).toEqual(new Set([id]));
    }
    await expect(page.getByText("1 selected")).toBeVisible();
});
