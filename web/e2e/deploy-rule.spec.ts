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

const GGUF_VARIANT = {
    key: "qwen3-0.6b-q8_0-gguf",
    name: "Qwen3 0.6B Q8_0",
    catalog_id: "qwen3-0.6b",
    installed: false,
    llama_cpp: true,
    reason: "cpu",
    experts_in_ram: false,
};
const FASTER_ON_CPU = "Runs faster on a CPU with llama.cpp: Qwen3 0.6B Q8_0, its GGUF variant";

type MockedPool = { fit: Record<string, unknown>; gguf_variant: unknown };

async function poolsChanged(page: Page, slug: string, change: (pool: MockedPool) => void) {
    await page.unroute(`**/api/models/${slug}/placement*`);
    await page.route(`**/api/models/${slug}/placement*`, async (route) => {
        const response = await route.fetch();
        const placement = await response.json();
        placement.pools.forEach(change);
        await route.fulfill({ response, json: placement });
    });
}

async function poolsWithoutGpu(page: Page, slug: string) {
    await poolsChanged(page, slug, (pool) => {
        pool.gguf_variant = GGUF_VARIANT;
    });
}

async function deployDialogOf(page: Page, slug: string, number: number) {
    await page.goto(`/models/${slug}/versions/${number}`);
    await page
        .getByRole("button", { name: `Deploy v${number}` })
        .first()
        .click();
    const dialog = page.getByRole("dialog", { name: `Deploy v${number}?` });
    await expect(dialog.getByText(/^(Needs|Waits for) /).first()).toBeVisible();
    return dialog;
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

    await test.step("on a pool with no GPU, a trained version is not pointed at llama.cpp", async () => {
        await poolsWithoutGpu(page, slug);
        const dialog = await deployDialogOf(page, slug, better);
        await expect(dialog).not.toContainText("Runs faster on a CPU");
        await dialog.getByRole("button", { name: "Cancel" }).click();
    });

    await test.step("a better version deploys from its page", async () => {
        await deployFromItsPage(page, slug, better);
    });

    await test.step("the version it replaced can always go back live", async () => {
        await deployFromItsPage(page, slug, 0);
        await deployFromItsPage(page, slug, better);
    });

    await test.step("on a pool with no GPU, a prompt-only version is pointed at llama.cpp", async () => {
        const dialog = await deployDialogOf(page, slug, 0);
        await expect(dialog).toContainText(FASTER_ON_CPU);
        await expect(dialog.getByRole("link", { name: /Qwen3 0\.6B Q8_0/ })).toHaveAttribute(
            "href",
            /^\/discover\/qwen3-0\.6b/,
        );
        await dialog.getByRole("button", { name: "Cancel" }).click();
    });

    await test.step("GPUs too small for the base point at the GGUF variant that fits them", async () => {
        await poolsChanged(page, slug, (pool) => {
            pool.fit = { ...pool.fit, level: "insufficient" };
            pool.gguf_variant = { ...GGUF_VARIANT, reason: "too_large", experts_in_ram: true };
        });
        await page.goto(`/models/${slug}/versions/0`);
        await page.getByRole("button", { name: "Deploy v0" }).first().click();
        const dialog = page.getByRole("dialog", { name: "Deploy v0?" });
        await expect(dialog).toContainText("Fits the GPUs of");
        await expect(dialog).toContainText(
            "Qwen3 0.6B Q8_0, its GGUF variant, experts partly in RAM",
        );
        await dialog.getByRole("button", { name: "Cancel" }).click();
    });

    await test.step("a GGUF mixture of experts says how many layers keep their experts in RAM", async () => {
        await poolsChanged(page, slug, (pool) => {
            pool.fit = { ...pool.fit, experts_in_ram: 15, expert_layers: 40 };
            pool.gguf_variant = null;
        });
        const dialog = await deployDialogOf(page, slug, 0);
        await expect(dialog).toContainText("the experts of 15 of 40 layers in RAM");
        await dialog.getByRole("button", { name: "Cancel" }).click();
        await page.unroute(`**/api/models/${slug}/placement*`);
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
