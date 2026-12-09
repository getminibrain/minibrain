import { type Page, expect, test } from "@playwright/test";
import { setupLink } from "./install";

const ADMIN = { email: "admin@example.com", password: "correct horse battery staple" };
const MODEL = { name: "Travel desk", api: "travel-desk" };
const DATASET = "Demo travel intents";
const BASE = "Qwen3 0.6B";
const STEPS = ["Data", "Models", "Trained", "Evaluated", "Live", "Connected", "Requests"];
const MODELS_API = "**/api/models";
const VERSIONS_API = "**/api/models/*/versions";
const SCORING_ERROR = "OutOfMemoryError: the GPU ran out of memory";
const BASE_DOWNLOADING = { availability: { state: "downloading", progress: 0.04, job_id: 1 } };
const BASE_BROKEN = {
    health: {
        state: "base_unusable",
        label: "Base download cancelled",
        detail: `Its base model ${BASE}: It was cancelled before it finished.`,
        actions: [{ kind: "open_base", label: "Open base model" }],
        files: [],
    },
};

type Row = { kind: string };
type Version = { job: Record<string, unknown> | null };

async function showCustomModelsAs(page: Page, change: Record<string, unknown> | null) {
    await page.unroute(MODELS_API);
    if (change) {
        await page.route(MODELS_API, async (route) => {
            const rows: Row[] = await (await route.fetch()).json();
            await route.fulfill({
                json: rows.map((row) => (row.kind === "custom" ? { ...row, ...change } : row)),
            });
        });
    }
    await page.reload();
}

function journeyStrip(page: Page) {
    return page.getByRole("main").locator("section", {
        has: page.getByRole("heading", { name: "From data to an app" }),
    });
}

test("core journey on a fresh install: data, model, train, deploy, key, call", async ({
    page,
    request,
}) => {
    await test.step("create the admin account from the setup link", async () => {
        await page.goto(setupLink());
        await page.getByLabel("Email").fill(ADMIN.email);
        await page.getByLabel("Password", { exact: true }).fill(ADMIN.password);
        await page.getByLabel("Password again").fill(ADMIN.password);
        await page.getByRole("button", { name: "Create admin account" }).click();
        await expect(page.getByRole("heading", { name: "Home", level: 1 })).toBeVisible();
        await expect(journeyStrip(page)).toContainText("0 of 7 steps have run on this install.");
    });

    await test.step("with no datasets on the install, Add model starts on No data yet", async () => {
        await page.goto("/models/new");
        await expect(page.getByRole("group", { name: "Dataset" })).toContainText("No data yet");
        await expect(
            page
                .getByText("Creates v0, the untrained baseline, not scored until it has data")
                .first(),
        ).toBeVisible();
        await page.goto("/");
    });

    await test.step("a fresh Home adds the demo data, in the Demo folder", async () => {
        await journeyStrip(page).getByRole("button", { name: "Add demo data" }).click();
        const dialog = page.getByRole("dialog", { name: "Add demo data" });
        await expect(dialog.getByRole("checkbox", { name: /^Sources and datasets/ })).toBeChecked();
        await expect(dialog.getByRole("checkbox", { name: /^A demo model/ })).not.toBeChecked();
        await dialog.getByRole("button", { name: "Add demo data" }).click();
        await expect(dialog).toBeHidden({ timeout: 60_000 });
        await expect(journeyStrip(page)).toContainText("1 of 7 steps have run on this install.");
        await expect(journeyStrip(page).getByRole("button", { name: "Add demo data" })).toHaveCount(
            0,
        );
        await page.getByRole("link", { name: "Data", exact: true }).click();
        await page
            .getByRole("treeitem", { name: /^Demo\b/ })
            .first()
            .click();
        const details = page.getByRole("region", { name: "Details" });
        await expect(details.getByRole("heading", { name: "Demo" })).toBeVisible();
        await expect(details.getByRole("button", { name: "Remove demo data" })).toHaveCount(0);
        await details.getByRole("link", { name: DATASET, exact: true }).click();
        await expect(details.getByRole("heading", { name: DATASET })).toBeVisible();
        await expect(details.getByRole("button", { name: /^Version 1/ })).toBeVisible();
    });

    await test.step("add a model: base, dataset and name; v0 is scored", async () => {
        await page.goto("/");
        await journeyStrip(page).getByRole("link", { name: "Add model" }).click();
        await page.getByRole("button", { name: "Base" }).click();
        await page.getByRole("combobox", { name: "Search base models" }).fill(BASE);
        await page.getByRole("option", { name: new RegExp(`^${BASE}`) }).click();
        await page.getByRole("button", { name: "Dataset" }).click();
        const datasets = page.getByRole("dialog", { name: "Choose a dataset" });
        await datasets.getByRole("combobox", { name: "Search: Choose a dataset" }).fill("travel");
        await expect(datasets.getByRole("option")).toHaveCount(1);
        await datasets.getByRole("option", { name: new RegExp(`^${DATASET}`) }).click();
        await expect(datasets).toBeHidden();
        await expect(page.getByRole("group", { name: "Dataset" })).toContainText(DATASET);
        const instructions = page.getByRole("group", { name: "Instructions" });
        await expect(instructions).toContainText(
            "Classify the input into exactly one label from this list:",
        );
        await instructions.getByRole("button", { name: "Edit instructions" }).click();
        await expect(instructions.getByRole("textbox", { name: "Instructions" })).toHaveValue(
            /^Classify the input into exactly one label from this list:\nbook_flight\n/,
        );
        await instructions.getByRole("button", { name: "Reset to default" }).click();
        await expect(instructions).toContainText("The task's default");
        await page.getByRole("textbox", { name: "Name", exact: true }).fill(MODEL.name);
        await page.getByRole("checkbox", { name: /I accept/ }).check();
        await page.getByRole("button", { name: "Create model" }).click();
        await expect(page.getByRole("heading", { name: MODEL.name, level: 1 })).toBeVisible();
        await expect(page.getByRole("link", { name: "Classify · 5 labels" })).toBeVisible();
        const baseline = page
            .getByRole("listitem")
            .filter({ has: page.getByRole("link", { name: "v0 · Baseline" }) });
        await expect(baseline).toContainText(/\d+(\.\d)?%/, { timeout: 60_000 });
    });

    await test.step("the model's status says when its base downloads or is broken", async () => {
        const status = page.getByRole("region", { name: `${MODEL.name} status` });
        await showCustomModelsAs(page, BASE_DOWNLOADING);
        await expect(status).toContainText(`Downloading ${BASE} 4%`);
        await showCustomModelsAs(page, BASE_BROKEN);
        await expect(page.getByRole("button", { name: "Deploy", exact: true })).toBeDisabled();
        await status.getByRole("button", { name: /^Base download cancelled/ }).click();
        await expect(page.getByRole("button", { name: "Open base model" })).toBeVisible();
        await page.keyboard.press("Escape");
        await showCustomModelsAs(page, null);
        await expect(status).toHaveText("Not deployed");
    });

    await test.step("a failed version says why in a box on its page", async () => {
        await page.route(VERSIONS_API, async (route) => {
            const versions: Version[] = await (await route.fetch()).json();
            await route.fulfill({
                json: versions.map((version) => ({
                    ...version,
                    status: "failed",
                    score: null,
                    job: { ...version.job, status: "failed", error: SCORING_ERROR },
                })),
            });
        });
        await page.goto(`/models/${MODEL.api}/versions/0`);
        await expect(page.getByText("Scoring failed")).toBeVisible();
        await expect(page.getByText(SCORING_ERROR)).toBeVisible();
        await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
        await page.unroute(VERSIONS_API);
        await page.goto(`/models/${MODEL.api}`);
        await expect(page.getByRole("region", { name: `${MODEL.name} status` })).toHaveText(
            "Not deployed",
        );
    });

    await test.step("train v1; it is scored against v0", async () => {
        await page.getByRole("button", { name: "Train", exact: true }).click();
        await page.getByRole("button", { name: "Train v1" }).click();
        await expect(page).toHaveURL(new RegExp(`/models/${MODEL.api}/versions/1$`));
        await expect(page.getByRole("main")).toContainText(/\+\d+(\.\d)? vs baseline/, {
            timeout: 60_000,
        });
    });

    await test.step("deploy v1", async () => {
        await page.getByRole("button", { name: "Deploy v1" }).click();
        const dialog = page.getByRole("dialog", { name: "Deploy v1?" });
        await dialog.getByRole("button", { name: "Deploy v1" }).click();
        await expect(dialog).toBeHidden();
        await page.getByRole("navigation", { name: "Breadcrumb" }).getByText(MODEL.name).click();
        await expect(page.getByRole("region", { name: `${MODEL.name} status` })).toContainText(
            "Deployed v1 on",
        );
    });

    let key = "";
    await test.step("create an API key on the model's API keys tab", async () => {
        const tabs = page.getByRole("navigation", { name: `${MODEL.name} pages` });
        await tabs.getByRole("link", { name: "API keys" }).click();
        await page.getByRole("main").getByRole("button", { name: "Create key" }).first().click();
        const form = page.getByRole("dialog", { name: "Create key" });
        await form.getByRole("textbox", { name: "Name" }).fill("travel-app");
        await form.getByRole("button", { name: "Create key" }).click();
        const shown = page.getByRole("dialog", { name: `Connect to ${MODEL.name}` });
        key = (await shown.getByText(/^mb_\S+$/).textContent()) ?? "";
        expect(key).toMatch(/^mb_/);
        await shown.getByRole("button", { name: "Done" }).click();
    });

    await test.step("call /v1/chat/completions with the key once the gateway has it", async () => {
        const call = () =>
            request.post("/v1/chat/completions", {
                headers: { Authorization: `Bearer ${key}` },
                data: {
                    model: MODEL.api,
                    messages: [{ role: "user", content: "my luggage did not arrive" }],
                },
            });
        await expect.poll(async () => (await call()).status(), { timeout: 10_000 }).toBe(200);
        const response = await call();
        expect(response.status()).toBe(200);
        const reply = await response.json();
        expect(reply.model).toBe(MODEL.api);
        expect(reply.choices[0].message.content).toBe("lost_luggage");
    });

    await test.step("Home shows every step of the journey done", async () => {
        await expect(async () => {
            await page.goto("/");
            await expect(journeyStrip(page)).toContainText("Every step has run.", {
                timeout: 2_000,
            });
        }).toPass({ timeout: 30_000 });
        const strip = journeyStrip(page);
        for (const step of STEPS) {
            await expect(strip.getByRole("listitem").filter({ hasText: step })).toContainText(
                `${step}, done`,
            );
        }
    });
});
