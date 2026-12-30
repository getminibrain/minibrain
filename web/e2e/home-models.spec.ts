import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const MODEL = { name: "Home order", preset: "classify", dataset: "demo-card-payments" };
const ORDER = "Needs attention first, then live by requests, then the most recently changed.";
const STEPS_LOADED = /(steps have|Every step has) run/;
const WEEK = [4, 5, 6, 7, 8, 9, 10].map((day) => `2026-12-${String(day).padStart(2, "0")}`);

type Row = {
    key: string;
    kind: string;
    name: string;
    updated_at: string;
    versions: unknown[];
    activity: Record<string, unknown>;
    deployment: Record<string, unknown>;
    usage: Record<string, unknown> | null;
};

type Shown = { name: string; state: string; requests: number; changed: string };

const MODELS: Shown[] = [
    { name: "Draft oldest", state: "not_deployed", requests: 0, changed: "2026-11-01T09:00:00Z" },
    { name: "Quiet live", state: "running", requests: 3, changed: "2026-12-09T09:00:00Z" },
    { name: "Draft new", state: "not_deployed", requests: 40, changed: "2026-12-08T09:00:00Z" },
    { name: "Busy live", state: "running", requests: 900, changed: "2026-11-02T09:00:00Z" },
    { name: "Draft old", state: "not_deployed", requests: 0, changed: "2026-12-01T09:00:00Z" },
    { name: "Down live", state: "unhealthy", requests: 1, changed: "2026-11-03T09:00:00Z" },
    { name: "Draft older", state: "not_deployed", requests: 0, changed: "2026-11-20T09:00:00Z" },
];
const FIRST_FIVE = ["Down live", "Busy live", "Quiet live", "Draft new", "Draft old"];

async function customRow(request: APIRequestContext): Promise<Row> {
    const headers = await signedInAdmin(request);
    const base = await demoBase(request, headers);
    await demoData(request, headers);
    const made = await request.post("/api/models", {
        headers,
        data: { base_model: base, ...MODEL },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    const rows: Row[] = await (await request.get("/api/models")).json();
    const found = rows.find((row) => row.key === slug);
    expect(found).toBeTruthy();
    return found as Row;
}

function shownRow(row: Row, model: Shown, index: number): Row {
    return {
        ...row,
        key: `home-order-${index}`,
        name: model.name,
        updated_at: model.changed,
        versions: [],
        activity: { ...row.activity, state: "idle" },
        deployment: { ...row.deployment, state: model.state, failure: null, waiting_for: null },
        usage: {
            days: WEEK,
            daily: [0, 0, 0, 0, 0, 0, model.requests],
            total: model.requests,
            previous: 0,
            failed: 0,
            last_at: model.changed,
            p50_ms: 80,
        },
    };
}

async function showModels(page: Page, row: Row, models: Shown[]) {
    await page.route("**/api/models", async (route) => {
        const rows: Row[] = await (await route.fetch()).json();
        const bases = rows.filter((item) => item.kind === "base");
        await route.fulfill({
            json: [...bases, ...models.map((model, index) => shownRow(row, model, index))],
        });
    });
}

function modelsPanel(page: Page) {
    return page.getByRole("main").locator("section", {
        has: page.getByRole("heading", { name: "Models", exact: true }),
    });
}

function shownNames(page: Page): Promise<(string | null)[]> {
    return modelsPanel(page)
        .locator("tr[data-row-id]")
        .evaluateAll((rows) => rows.map((item) => item.getAttribute("aria-label")));
}

test("Home lists five models: what needs attention, then live by requests, then the newest changes", async ({
    page,
}) => {
    const row = await customRow(page.request);

    await test.step("seven models show five, the caption counts them and the tip gives the order", async () => {
        await showModels(page, row, MODELS);
        await page.goto("/");
        await expect.poll(() => shownNames(page)).toEqual(FIRST_FIVE);
        await expect(modelsPanel(page)).toContainText("5 of 7");
        await expect(page.getByText(STEPS_LOADED)).toBeVisible();
        await modelsPanel(page).getByRole("button", { name: "About models" }).hover();
        await expect(page.getByText(ORDER)).toBeVisible();
    });

    await test.step("five models or fewer show all, with no count", async () => {
        await page.unroute("**/api/models");
        await showModels(page, row, MODELS.slice(0, 4));
        await page.goto("/");
        await expect
            .poll(() => shownNames(page))
            .toEqual(["Busy live", "Quiet live", "Draft new", "Draft oldest"]);
        await expect(modelsPanel(page)).not.toContainText(" of 4");
    });
});
