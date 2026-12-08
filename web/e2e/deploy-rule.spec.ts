import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const MODEL = { name: "Rule check", preset: "classify", dataset: "demo-travel-intents" };

type Version = { number: number; status: string };
type Csrf = Record<string, string>;

async function scored(request: APIRequestContext, slug: string, number: number) {
    await expect
        .poll(
            async () => {
                const versions: Version[] = await (
                    await request.get(`/api/models/${slug}/versions`)
                ).json();
                return versions.find((version) => version.number === number)?.status;
            },
            { timeout: 60_000 },
        )
        .toBe("ready");
}

async function trained(request: APIRequestContext, headers: Csrf, slug: string): Promise<number> {
    const started = await request.post(`/api/models/${slug}/versions`, {
        headers,
        data: { kind: "lora" },
    });
    expect(started.ok(), await started.text()).toBeTruthy();
    const number: number = (await started.json()).number;
    await scored(request, slug, number);
    return number;
}

async function live(request: APIRequestContext, slug: string): Promise<number | null> {
    return (await (await request.get(`/api/models/${slug}`)).json()).current_version;
}

async function deployFromItsPage(page: Page, slug: string, number: number) {
    await page.goto(`/models/${slug}/versions/${number}`);
    const deploy = page.getByRole("button", { name: `Deploy v${number}` }).first();
    await expect(deploy).toBeEnabled();
    await deploy.click();
    const dialog = page.getByRole("dialog");
    if (await dialog.isVisible()) {
        await dialog.getByRole("button", { name: /^Deploy/ }).click();
    }
    await expect.poll(() => live(page.request, slug), { timeout: 30_000 }).toBe(number);
}

test("a version that fails the deploy rule cannot go live, and a rollback is never blocked", async ({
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
    await scored(page.request, slug, 0);
    const promoted = await page.request.post(`/api/models/${slug}/versions/0/promote`, {
        headers,
        data: {},
    });
    expect(promoted.ok(), await promoted.text()).toBeTruthy();
    const better = await trained(page.request, headers, slug);

    await test.step("a better version deploys from its page", async () => {
        await deployFromItsPage(page, slug, better);
    });

    await test.step("the version it replaced can always go back live", async () => {
        await deployFromItsPage(page, slug, 0);
        await deployFromItsPage(page, slug, better);
    });

    await test.step("a version below the rule's threshold cannot be deployed", async () => {
        const rule = {
            thresholds: [{ metric: "label_accuracy", op: ">=", value: 0.99 }],
            beats_live: true,
        };
        const saved = await page.request.put(`/api/models/${slug}/promotion`, {
            headers,
            data: rule,
        });
        expect(saved.ok(), await saved.text()).toBeTruthy();
        const blocked = await trained(page.request, headers, slug);
        await page.goto(`/models/${slug}/versions/${blocked}`);
        await expect(
            page.getByRole("button", { name: `Deploy v${blocked}` }).first(),
        ).toBeDisabled();
        await expect(page.getByText("Not met: label accuracy below 99%")).toBeVisible();
        expect(await live(page.request, slug)).toBe(better);
    });
});
