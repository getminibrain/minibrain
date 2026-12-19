import { type APIRequestContext, expect, test } from "@playwright/test";
import { demoBase, signedInAdmin } from "./admin";

const MODEL = { name: "Night shift", preset: "general", instructions: "Answer the night desk." };
const HOLD = "Wait for a model to load";

type Version = { number: number; status: string };
type Row = { key: string; deployment: { state: string; load_seconds: number | null } };

async function deployedModel(request: APIRequestContext): Promise<string> {
    const headers = await signedInAdmin(request);
    const base = await demoBase(request, headers);
    const made = await request.post("/api/models", {
        headers,
        data: { base_model: base, ...MODEL },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    await expect
        .poll(async () => {
            const versions: Version[] = await (
                await request.get(`/api/models/${slug}/versions`)
            ).json();
            return versions.find((version) => version.number === 0)?.status;
        })
        .toBe("ready");
    const promoted = await request.post(`/api/models/${slug}/versions/0/promote`, {
        headers,
        data: {},
    });
    expect(promoted.ok(), await promoted.text()).toBeTruthy();
    return slug;
}

async function rowOf(request: APIRequestContext, slug: string): Promise<Row | undefined> {
    const rows: Row[] = await (await request.get("/api/models")).json();
    return rows.find((row) => row.key === slug);
}

test("an On demand model reads Unloaded, loads on request and records the load", async ({
    page,
}) => {
    const slug = await deployedModel(page.request);
    const status = page.getByRole("region", { name: `${MODEL.name} status` });

    await test.step("an unloaded model says it loads on the next request, never down", async () => {
        await page.goto(`/models/${slug}`);
        await expect(status).toHaveText("Deployed v0 on local");
        const unloaded = await page.request.post("/e2e/unload", { data: { model: slug } });
        expect(unloaded.ok(), await unloaded.text()).toBeTruthy();
        await page.reload();
        await expect(status).toHaveText("Unloaded · loads on the next request");
        await expect(status).not.toContainText("Down");
        await page.goto("/models");
        const row = page.getByRole("listitem", { name: MODEL.name });
        await expect(row).toContainText("Unloaded · v0 · loads on the next request");
    });

    await test.step("a request loads it while it reads Loading, then it is deployed", async () => {
        const loaded = await page.request.post("/e2e/load", { data: { model: slug } });
        expect(loaded.ok(), await loaded.text()).toBeTruthy();
        await page.goto(`/models/${slug}`);
        await expect(status).toHaveText(/Loading v0 on local|Deployed v0 on local/);
        await expect(status).toHaveText("Deployed v0 on local", { timeout: 30_000 });
        await expect
            .poll(async () => (await rowOf(page.request, slug))?.deployment.load_seconds ?? null, {
                timeout: 30_000,
            })
            .not.toBeNull();
    });

    await test.step("unloaded again, it says about how long a load takes", async () => {
        await page.request.post("/e2e/unload", { data: { model: slug } });
        await page.reload();
        await expect(status).toHaveText(/^Unloaded · loads on the next request in about \d+ s$/);
    });

    await test.step("Monitoring lists the load and Activity says why it unloaded and loaded", async () => {
        await page.goto(`/models/${slug}/monitoring`);
        const loads = page.getByRole("main").locator("section", {
            has: page.getByRole("heading", { name: "Loads on request" }),
        });
        await expect(loads.getByRole("row")).toHaveCount(2);
        await expect(loads).toContainText("Ready");
        await page.goto(`/models/${slug}/activity`);
        await expect(page.getByRole("main")).toContainText(`Unloaded ${slug} to free its GPUs`);
        await expect(page.getByRole("main")).toContainText(`Loaded ${slug} on request in`);
        await page.request.post("/e2e/load", { data: { model: slug } });
    });
});

test("the wait for a model to load is one install-wide setting", async ({ page }) => {
    await signedInAdmin(page.request);
    await page.goto("/settings/network");
    const field = page.getByRole("textbox", { name: HOLD });
    await expect(field).toHaveValue("5");
    await field.fill("3");
    await page.getByRole("button", { name: "Save" }).click();
    await expect
        .poll(async () => {
            const policies: { name: string; value: number }[] = await (
                await page.request.get("/api/policies")
            ).json();
            return policies.find((item) => item.name === "load_hold_minutes")?.value;
        })
        .toBe(3);
    const restored = await page.request.put("/api/policies/load_hold_minutes", {
        headers: await signedInAdmin(page.request),
        data: { value: 5 },
    });
    expect(restored.ok(), await restored.text()).toBeTruthy();
});
