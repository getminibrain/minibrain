import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";
import { guardBrowser } from "./browserGuard";

const MODEL = { name: "Every page", preset: "classify", dataset: "demo-travel-intents" };
const PAGES = [
    "/",
    "/models",
    "/models/new",
    "/discover",
    "/discover/compare",
    "/playground",
    "/data",
    "/training",
    "/jobs",
    "/evaluations",
    "/feedback",
    "/rebases",
    "/infrastructure",
    "/infrastructure/machines",
    "/infrastructure/storage",
    "/infrastructure/setup",
    "/api-keys",
    "/developers",
    "/developers/management",
    "/monitor",
    "/monitor/requests",
    "/settings/profile",
    "/settings/preferences",
    "/settings/compute",
    "/settings/observability",
    "/settings/install",
    "/settings/accounts",
    "/settings/sign-in",
    "/settings/models",
    "/settings/reference-models",
    "/settings/connections",
    "/settings/data",
    "/settings/storage",
    "/settings/network",
    "/settings/encryption",
    "/settings/audit",
    "/settings/request-logs",
];
const MODEL_TABS = [
    "",
    "/versions",
    "/evaluation",
    "/monitoring",
    "/api",
    "/activity",
    "/settings",
    "/train",
];

type Version = { number: number; status: string };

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
    return slug;
}

function watch(page: Page): string[] {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(`${page.url()}: ${error.message}`));
    page.on("response", (response) => {
        if (response.status() >= 500) {
            problems.push(`${page.url()}: ${response.status()} from ${response.url()}`);
        }
    });
    return problems;
}

test("every page opens without an error, for an admin with a scored model", async ({
    page,
    baseURL,
}) => {
    const slug = await scoredModel(page.request);
    const problems = watch(page);
    const guarded = await guardBrowser(page, new URL(baseURL ?? "").origin);
    const paths = [
        ...PAGES,
        ...MODEL_TABS.map((tab) => `/models/${slug}${tab}`),
        `/models/${slug}/versions/0`,
        `/models/${slug}/versions/0/card`,
    ];
    for (const path of paths) {
        await test.step(path, async () => {
            await page.goto(path);
            await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
            await expect(page.getByText("This page hit an unexpected error")).toHaveCount(0);
            await expect(
                page.getByText(/^(Page|Model|Version|Model card|Job|Dataset) not found$/),
            ).toHaveCount(0);
            problems.push(...(await guarded()));
        });
    }
    expect(problems).toEqual([]);
});
