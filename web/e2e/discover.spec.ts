import { type Page, expect, test } from "@playwright/test";
import { demoBase, signedInAdmin } from "./admin";
import { countRowRenders, rowRendersDuring } from "./renders";

const EMBEDDER = "granite-embedding-30m-english";
type Added = { availability: { state: string }; removing: boolean };
type Entry = { id: string; name: string; variants: { id: string }[]; added: Added[] };

async function entryOf(page: Page, id: string): Promise<Entry> {
    const catalog = await (await page.request.get("/api/catalog")).json();
    return catalog.entries.find((entry: Entry) => entry.id === id);
}

async function downloaded(page: Page, id: string): Promise<boolean> {
    const entry = await entryOf(page, id);
    return entry.added.some((added) => added.availability.state === "available" && !added.removing);
}

async function download(page: Page, headers: Record<string, string>, id: string): Promise<void> {
    if (await downloaded(page, id)) {
        return;
    }
    const variant = (await entryOf(page, id)).variants[0].id;
    await page.request.post(`/api/catalog/${id}/download`, {
        headers,
        data: { variant, accept_license: true },
    });
    await expect.poll(() => downloaded(page, id), { timeout: 60_000 }).toBe(true);
}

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

test("Remove download names what needs a base and refuses until nothing does", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: { name: "Keeps its base", base_model: base, preset: "classify", labels: ["a", "b"] },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const name = (await entryOf(page, base)).name;
    await page.goto("/discover");
    const row = page.locator(`tbody tr[data-row-id="${base}"]`);
    await expect(row.getByText("Downloaded", { exact: true })).toBeVisible();
    await row.hover();
    await row.getByRole("button", { name: "Remove download" }).click();
    const dialog = page.getByRole("dialog", { name: `${name} is in use` });
    await expect(dialog.getByRole("link", { name: "Keeps its base" })).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Remove download" })).toHaveCount(0);
    await dialog.getByRole("button", { name: "Close", exact: true }).first().click();
    await expect(dialog).toBeHidden();
});

test("removing an embedding model names its indexes, which search again once it is back", async ({
    page,
}) => {
    const headers = await signedInAdmin(page.request);
    await download(page, headers, EMBEDDER);
    const made = await page.request.post("/api/models", {
        headers,
        data: { name: "Searches with Granite", preset: "answer" },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    await page.request.put(`/api/models/${slug}/index`, { headers, data: { retrieval: "on" } });
    const name = (await entryOf(page, EMBEDDER)).name;

    await page.goto(`/discover/${EMBEDDER}`);
    const sheet = page.getByRole("dialog", { name });
    await sheet.getByRole("button", { name: "Remove download" }).click();
    const confirm = page.getByRole("dialog", { name: `Remove ${name} download?` });
    await expect(confirm.getByText(/^Search stops in \d+ index/)).toBeVisible();
    await expect(confirm.getByRole("link", { name: "Searches with Granite" })).toBeVisible();
    const remove = confirm.getByRole("button", { name: "Remove download" });
    await expect(remove).toBeDisabled();
    await confirm.getByRole("checkbox", { name: /^Stop search in/ }).click();
    await remove.click();
    await expect(confirm).toBeHidden();
    await expect(sheet.getByRole("button", { name: /^Download · / })).toBeVisible({
        timeout: 30_000,
    });

    await page.goto(`/models/${slug}/index`);
    await expect(page.getByText("Not on this install")).toBeVisible();
    await download(page, headers, EMBEDDER);
    await page.reload();
    await expect(page.getByText("Not on this install")).toHaveCount(0);
});
