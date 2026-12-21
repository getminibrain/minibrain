import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const MODEL = { name: "GPU class check", preset: "classify", dataset: "demo-travel-intents" };
const GIB = 1024 ** 3;

type Csrf = Record<string, string>;
type Version = { number: number; status: string };
type MockedPool = { name: string; gpu: Record<string, unknown> | null };

async function scored(request: APIRequestContext, slug: string) {
    await expect
        .poll(
            async () => {
                const versions: Version[] = await (
                    await request.get(`/api/models/${slug}/versions`)
                ).json();
                return versions.find((version) => version.number === 0)?.status;
            },
            { timeout: 60_000 },
        )
        .toBe("ready");
}

async function sharing(request: APIRequestContext, headers: Csrf, value: boolean) {
    const saved = await request.put("/api/policies/gpu_sharing", { headers, data: { value } });
    expect(saved.ok(), await saved.text()).toBeTruthy();
}

async function gpuOf(page: Page, slug: string, largest: number) {
    await page.unroute(`**/api/models/${slug}/placement*`);
    await page.route(`**/api/models/${slug}/placement*`, async (route) => {
        const response = await route.fetch();
        const placement = await response.json();
        placement.sizing.sharing = true;
        for (const pool of placement.pools as MockedPool[]) {
            pool.gpu = {
                default_class: "always_on",
                default_reason: `Pool ${pool.name} has a free GPU for it.`,
                always_on: null,
                fixed: null,
                largest_bytes: largest,
            };
        }
        await route.fulfill({ response, json: placement });
    });
}

async function openDeploy(page: Page, slug: string) {
    await page.goto(`/models/${slug}/versions/0`);
    await page.getByRole("button", { name: "Deploy v0" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Deploy v0?" });
    await expect(dialog.getByText(/^Runs on /)).toBeVisible();
    return dialog;
}

test("the Deploy dialog sizes a Fixed deployment and says what its memory holds", async ({
    page,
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
    await scored(page.request, slug);
    await sharing(page.request, headers, true);

    await test.step("a pool with a free GPU defaults to Always on and says why", async () => {
        await gpuOf(page, slug, 24 * GIB);
        const dialog = await openDeploy(page, slug);
        await expect(dialog.getByRole("combobox", { name: "GPU class" })).toContainText(
            "Always on",
        );
        await expect(dialog).toContainText("Whole GPUs, never unloaded.");
        await expect(dialog).toContainText("has a free GPU for it.");
        await dialog.getByRole("button", { name: "Cancel" }).click();
    });

    await test.step("Fixed refuses less than its minimum and states it", async () => {
        const dialog = await openDeploy(page, slug);
        await dialog.getByRole("combobox", { name: "GPU class" }).click();
        await page.getByRole("option", { name: /^Fixed/ }).click();
        await expect(dialog.getByLabel("Longest request")).toBeVisible();
        const memory = dialog.getByLabel("Memory");
        await expect(dialog).toContainText(
            /At least [\d.]+ GB: the weights, the engine's own memory and one request of [\d,]+ tokens\./,
        );
        await memory.fill("1");
        await memory.blur();
        await expect(dialog.getByRole("alert")).toContainText(/^Fixed needs at least [\d.]+ GB/);
        await expect(dialog.getByRole("button", { name: "Deploy v0" })).toBeDisabled();
        await memory.fill("12");
        await memory.blur();
        const holds = dialog.getByTestId("gpu-holds");
        await expect(holds).toContainText(/^12\.0 GB: /);
        await expect(holds).toContainText(/at once.*More wait in a queue\./);
        await expect(dialog.getByRole("button", { name: "Deploy v0" })).toBeEnabled();
        await dialog.getByRole("button", { name: "Cancel" }).click();
    });

    await test.step("a size no GPU of the pool holds offers the longest request that fits", async () => {
        await gpuOf(page, slug, 8 * GIB);
        const dialog = await openDeploy(page, slug);
        await dialog.getByRole("combobox", { name: "GPU class" }).click();
        await page.getByRole("option", { name: /^On demand/ }).click();
        await expect(dialog.getByRole("alert")).toContainText(/^Needs [\d.]+ GB on one GPU/);
        const fit = dialog.getByRole("button", { name: /^Use [\d,]+ tokens$/ });
        await fit.click();
        await expect(dialog.getByRole("alert")).toHaveCount(0);
        await expect(dialog.getByTestId("gpu-holds")).toContainText("More wait in a queue.");
        await dialog.getByRole("button", { name: "Cancel" }).click();
        await page.unroute(`**/api/models/${slug}/placement*`);
    });

    await sharing(page.request, headers, false);
});
