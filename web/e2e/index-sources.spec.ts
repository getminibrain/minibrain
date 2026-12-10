import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";
import { STATE_DIR } from "./install";

const FOLDER = `${STATE_DIR}/handbook`;
const MODEL = { name: "Handbook index", api: "handbook-index" };
const FILES_API = `**/api/models/${MODEL.api}/index/files`;
const HR_POLICY = "# HR policy\n\nAsk your manager before you book leave.\n";

function writeHandbook() {
    rmSync(FOLDER, { recursive: true, force: true });
    mkdirSync(FOLDER, { recursive: true });
    writeFileSync(`${FOLDER}/travel.md`, "# Travel\n\nTrains for trips under four hours.\n");
    writeFileSync(`${FOLDER}/expenses.md`, "# Expenses\n\nReceipts within 30 days.\n");
}

test("an index syncs a folder into its documents, mirrors deletions and drops a removed source", async ({
    page,
}) => {
    const headers = await signedInAdmin(page.request);
    writeHandbook();

    await test.step("Folder sources is a list of full paths", async () => {
        await page.goto("/settings/data");
        const folders = page.getByRole("list", { name: "Folders" });
        await folders.getByRole("textbox").first().fill("handbook");
        await expect(page.getByText("Give the full path, starting with /")).toBeVisible();
        await folders.getByRole("textbox").first().fill(STATE_DIR);
        await page.getByRole("button", { name: "Add folder" }).click();
        await folders.getByRole("textbox").nth(1).fill(`${STATE_DIR}/`);
        await expect(page.getByText("Already listed")).toBeVisible();
        await folders.getByRole("button", { name: `Remove ${STATE_DIR}/` }).click();
        await page.getByRole("button", { name: "Save" }).click();
        await page.reload();
        await expect(page.getByRole("list", { name: "Folders" }).getByRole("textbox")).toHaveValue(
            STATE_DIR,
        );
    });

    await test.step("add an answer model", async () => {
        const made = await page.request.post("/api/models", {
            headers,
            data: { name: MODEL.name, preset: "answer" },
        });
        expect(made.ok(), await made.text()).toBeTruthy();
        await page.request.put(`/api/models/${MODEL.api}/index`, {
            headers,
            data: { retrieval: "on" },
        });
    });

    await test.step("add the folder and sync without reloading", async () => {
        await page.goto(`/models/${MODEL.api}/index`);
        await page.getByRole("button", { name: "Add source" }).click();
        const dialog = page.getByRole("dialog", { name: "Add a source" });
        await dialog.getByRole("radio", { name: /Server folder/ }).click();
        await dialog.getByRole("textbox", { name: "Folder" }).fill(FOLDER);
        await dialog.getByRole("button", { name: "Add source" }).click();
        await expect(dialog).toBeHidden();
        const sources = page.getByRole("list", { name: "Sources" });
        await expect(sources).toContainText("0 documents");
        await page.getByRole("button", { name: "Sync", exact: true }).click();
        const documents = page.getByRole("table");
        await expect(documents.getByText("Travel", { exact: true })).toBeVisible({
            timeout: 90_000,
        });
        await expect(documents.getByText("Expenses", { exact: true })).toBeVisible();
        await expect(page.getByText("2 as of the last sync")).toBeVisible();
    });

    await test.step("the switch at the top turns retrieval off and on", async () => {
        const retrieval = page.getByRole("switch");
        await expect(retrieval).toBeChecked();
        await expect(page.getByText("Answers use this index")).toBeVisible();
        await retrieval.click();
        await expect(page.getByText("Answers don't use this index")).toBeVisible();
        await expect(page.getByText("The model answers without its 2 documents.")).toBeVisible();
        await page.reload();
        await expect(page.getByRole("switch")).not.toBeChecked();
        await page.getByRole("switch").click();
        await expect(page.getByText("Answers use this index")).toBeVisible();
    });

    await test.step("a file deleted from the folder leaves at the next sync", async () => {
        rmSync(`${FOLDER}/expenses.md`);
        await page.getByRole("button", { name: "Sync", exact: true }).click();
        await expect(page.getByText("1 as of the last sync")).toBeVisible({ timeout: 60_000 });
        await expect(page.getByRole("table").getByText("Expenses", { exact: true })).toHaveCount(0);
    });

    await test.step("Try a search opens a dialog", async () => {
        await page.getByRole("button", { name: "Try a search" }).click();
        const search = page.getByRole("dialog", { name: "Try a search" });
        await search.getByRole("textbox", { name: "Question" }).fill("trains for trips");
        await search.getByRole("button", { name: "Search" }).click();
        await expect(search.getByText("Travel", { exact: true })).toBeVisible();
        await page.keyboard.press("Escape");
    });

    await test.step("removing the source removes its documents at once", async () => {
        const row = page.getByRole("list", { name: "Sources" }).getByRole("listitem").first();
        await row.hover();
        await row.getByRole("button", { name: `Remove ${FOLDER}` }).click();
        await page.getByRole("button", { name: "Remove source" }).click();
        await expect(page.getByRole("list", { name: "Sources" })).toHaveCount(0);
        await expect(page.getByText("0 as of the last sync")).toBeVisible();
        await expect(page.getByText("No documents yet. Add a source, then sync.")).toBeVisible();
    });

    await test.step("an upload while minibrain restarts says so, and the next one works", async () => {
        await page.getByRole("button", { name: "Add source" }).click();
        const dialog = page.getByRole("dialog", { name: "Add a source" });
        await dialog
            .locator('input[type="file"]')
            .setInputFiles([
                { name: "hr-policy.md", mimeType: "text/markdown", buffer: Buffer.from(HR_POLICY) },
            ]);
        await page.route(FILES_API, (route) => route.fulfill({ status: 502, body: "" }), {
            times: 1,
        });
        await dialog.getByRole("button", { name: "Add source" }).click();
        await expect(dialog).toContainText("minibrain isn't responding");
        await dialog.getByRole("button", { name: "Add source" }).click();
        await expect(dialog).toBeHidden();
        await expect(page.getByRole("list", { name: "Sources" })).toBeVisible();
    });
});
