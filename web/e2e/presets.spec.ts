import { type APIRequestContext, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

type Version = { number: number; status: string };

const PRESETS = [
    {
        name: "Invoice extract",
        preset: "extract",
        dataset: "demo-invoice-fields",
        view: "Wrong fields",
    },
    { name: "Reply rewrite", preset: "rewrite", dataset: "demo-reply-drafts", view: "Rewrites" },
    {
        name: "Shop queries",
        preset: "sql",
        dataset: "demo-shop-questions",
        view: "Queries",
        database: { demo: "shop" },
    },
];

async function firstScored(request: APIRequestContext, slug: string) {
    await expect
        .poll(
            async () => {
                const versions: Version[] = await (
                    await request.get(`/api/models/${slug}/versions`)
                ).json();
                return versions.find((version) => version.number === 0)?.status;
            },
            { timeout: 90_000 },
        )
        .toBe("ready");
}

for (const model of PRESETS) {
    test(`${model.preset}: from demo data to version 0 scored, with its evaluation view`, async ({
        page,
    }) => {
        const headers = await signedInAdmin(page.request);
        const base = await demoBase(page.request, headers);
        await demoData(page.request, headers);
        const made = await page.request.post("/api/models", {
            headers,
            data: {
                base_model: base,
                name: model.name,
                preset: model.preset,
                dataset: model.dataset,
                ...("database" in model ? { database: model.database } : {}),
            },
        });
        expect(made.ok(), await made.text()).toBeTruthy();
        const slug: string = (await made.json()).slug;
        await firstScored(page.request, slug);
        await page.goto(`/evaluations?version=${slug}@0`);
        await expect(page.getByRole("heading", { name: model.view }).first()).toBeVisible();
    });
}
