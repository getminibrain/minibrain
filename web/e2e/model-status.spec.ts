import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const MODEL = { name: "Status check", preset: "classify", dataset: "demo-travel-intents" };
const PORT_WAIT = {
    label: "Waiting for a free port on gpu-7.internal",
    fix: "Undeploy another model in local, or restart the worker with more --engine-ports.",
};

type Version = { number: number; status: string; job: Record<string, unknown> | null };
type Row = { key: string; deployment: Record<string, unknown> };

async function scoredModel(request: APIRequestContext): Promise<string> {
    const headers = await signedInAdmin(request);
    const base = await demoBase(request, headers);
    await demoData(request, headers);
    const made = await request.post("/api/models", {
        headers,
        data: { base_model: base, ...MODEL },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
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
    const promoted = await request.post(`/api/models/${slug}/versions/0/promote`, {
        headers,
        data: {},
    });
    expect(promoted.ok(), await promoted.text()).toBeTruthy();
    return slug;
}

async function showTraining(page: Page, slug: string) {
    await page.route(`**/api/models/${slug}/versions`, async (route) => {
        const versions: Version[] = await (await route.fetch()).json();
        const training = {
            ...versions[0],
            number: 1,
            status: "training",
            current: false,
            score: null,
            job: { ...versions[0].job, id: 999, kind: "train", status: "running", progress: 0.4 },
        };
        await route.fulfill({ json: [training, ...versions] });
    });
}

async function showWaiting(page: Page, slug: string) {
    await page.route("**/api/models", async (route) => {
        const rows: Row[] = await (await route.fetch()).json();
        await route.fulfill({
            json: rows.map((row) =>
                row.key === slug
                    ? {
                          ...row,
                          deployment: {
                              ...row.deployment,
                              state: "starting",
                              waiting_for: PORT_WAIT,
                          },
                      }
                    : row,
            ),
        });
    });
}

test("one status area holds what happens to a model and to each version", async ({ page }) => {
    const slug = await scoredModel(page.request);
    const status = page.getByRole("region", { name: `${MODEL.name} status` });

    await test.step("the status line sits under the name and holds the deployment", async () => {
        await page.goto(`/models/${slug}`);
        await expect(page.getByRole("heading", { name: MODEL.name, level: 1 })).toBeVisible();
        await expect(status).toHaveText("Deployed v0 on local");
        await expect(page.getByRole("main").getByText(slug, { exact: true }).first()).toBeVisible();
    });

    await test.step("a running version joins it, with its share", async () => {
        await showTraining(page, slug);
        await page.reload();
        await expect(status).toContainText("Training v1 · 40%");
        await expect(status).toContainText("Deployed v0 on local");
        await status.getByRole("link", { name: /Training v1/ }).click();
        await expect(page).toHaveURL(new RegExp(`/models/${slug}/versions/1$`));
        await expect(
            page.getByRole("heading", { name: `${MODEL.name} · v1`, level: 1 }),
        ).toBeVisible();
        await expect(
            page
                .getByRole("navigation", { name: `${MODEL.name} pages` })
                .getByRole("link", { name: "Versions" }),
        ).toHaveAttribute("aria-current", "page");
        const trail = page.getByRole("navigation", { name: "Breadcrumb" });
        await expect(trail).toHaveCount(1);
        await expect(trail.getByRole("link", { name: "Versions" })).toHaveAttribute(
            "href",
            `/models/${slug}/versions`,
        );
        await expect(page.getByRole("region", { name: "v1 status" })).toContainText(
            "Training · 40%",
        );
        await expect(page.getByRole("main")).toContainText("Running · 40%");
        await page.unroute(`**/api/models/${slug}/versions`);
    });

    await test.step("the live version says where it is deployed", async () => {
        await page.goto(`/models/${slug}/versions/0`);
        await expect(page.getByRole("region", { name: "v0 status" })).toHaveText(
            "Deployed on local",
        );
    });

    await test.step("a model waiting for a free port says so, with the fix on hover", async () => {
        await showWaiting(page, slug);
        await page.goto(`/models/${slug}`);
        await expect(status).toHaveText(PORT_WAIT.label);
        await status.getByRole("button", { name: PORT_WAIT.label }).hover();
        await expect(page.locator("[data-slot=tooltip-content]")).toContainText(PORT_WAIT.fix);
        await page.unroute("**/api/models");
    });

    await test.step("each version row links its model card, and About links the current one", async () => {
        await page.goto(`/models/${slug}`);
        const card = page.getByRole("link", { name: "Model card of v0" });
        await card.focus();
        await expect(card).toBeVisible();
        await expect(page.getByRole("link", { name: "All versions" })).toHaveCount(0);
        await expect(page.getByRole("link", { name: "v0 card" }).first()).toHaveAttribute(
            "href",
            `/models/${slug}/versions/0/card`,
        );
    });

    await test.step("Activity is a table of who, what, version and details", async () => {
        await page.goto(`/models/${slug}/activity`);
        const table = page.getByRole("table", { name: `Activity of ${MODEL.name}` });
        for (const column of ["When", "Who", "What", "Version", "Details"]) {
            await expect(table.getByRole("columnheader", { name: column })).toBeVisible();
        }
        const deployed = table.getByRole("row").filter({ hasText: "Deployed" });
        await expect(deployed).toContainText("v0");
        await expect(deployed.getByRole("link", { name: "local" })).toBeVisible();
    });
});

test("a model with no data offers Add data where Train was, and About links to its data page", async ({
    page,
}) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    const made = await page.request.post("/api/models", {
        headers,
        data: { base_model: base, name: "No data model" },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    const dataHref = `/data?model=${slug}`;
    const main = page.getByRole("main");

    await test.step("the header shows an enabled Add data link instead of a disabled Train", async () => {
        await page.goto(`/models/${slug}`);
        await expect(page.getByRole("heading", { name: "No data model", level: 1 })).toBeVisible();
        const add = main.getByRole("link", { name: "Add data", exact: true });
        await expect(add.first()).toBeVisible();
        await expect(main.getByRole("button", { name: "Train", exact: true })).toHaveCount(0);
        for (const link of await add.all()) {
            await expect(link).toHaveAttribute("href", dataHref);
        }
        await expect(add).toHaveCount(2);
    });

    await test.step("the data page lets the model pick a dataset and leads back to training", async () => {
        await main.getByRole("link", { name: "Add data", exact: true }).first().click();
        await expect(page).toHaveURL(new RegExp(`/data\\?model=${slug}$`));
        await expect(page.getByRole("heading", { name: "Data", level: 1 })).toBeVisible();
        await expect(
            page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", {
                name: "No data model",
            }),
        ).toHaveAttribute("href", `/models/${slug}`);
        await expect(main.getByRole("link", { name: "New dataset" })).toBeVisible();
        await expect(main.getByRole("link", { name: "Train", exact: true })).toHaveCount(0);
        await demoData(page.request, headers);
        const chosen = await page.request.put(`/api/models/${slug}/dataset`, {
            headers,
            data: { dataset: "demo-travel-intents" },
        });
        expect(chosen.ok(), await chosen.text()).toBeTruthy();
        await page.reload();
        await expect(main.getByRole("link", { name: "Train", exact: true })).toHaveAttribute(
            "href",
            `/models/${slug}/train`,
        );
    });

    await test.step("with data, the model page shows Train again", async () => {
        await page.goto(`/models/${slug}`);
        await expect(main.getByRole("button", { name: "Train", exact: true })).toBeEnabled();
        await expect(main.getByRole("link", { name: "Add data", exact: true })).toHaveCount(0);
    });
});
