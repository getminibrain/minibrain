import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";
import { STATE_DIR } from "./install";

const HOST = "gpu-e2e-01";
const POOL = "gpu-e2e";
const HARDWARE = {
    system: "Linux",
    arch: "x86_64",
    cpu_count: 16,
    ram_bytes: 64 * 1024 ** 3,
    accelerator: "cuda",
    accelerator_name: "NVIDIA L4",
    gpus: [{ name: "NVIDIA L4", memory_bytes: 24 * 1024 ** 3 }],
};

test("approving a machine that asked to join closes the dialog without an error", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    const key = `mbr_${randomBytes(32).toString("base64url")}`;
    const asked = await page.request.post("/internal/join/requests", {
        headers: { Authorization: `Bearer ${key}` },
        data: { host: HOST, pool: POOL, hardware: HARDWARE },
    });
    expect(asked.status(), await asked.text()).toBe(201);
    const code: string = (await asked.json()).code;

    await test.step("Approve on Infrastructure › Machines", async () => {
        await page.goto("/infrastructure/machines");
        const waiting = page.getByRole("row").filter({ hasText: code });
        await expect(waiting).toBeVisible();
        await waiting.getByRole("button", { name: "Approve" }).click();
        const dialog = page.getByRole("dialog", { name: `Approve ${HOST}?` });
        await dialog.getByRole("button", { name: "Approve" }).click();
        await expect(dialog).toBeHidden();
        await expect(page.getByText(/Request failed/)).toHaveCount(0);
        await expect(page.getByRole("row").filter({ hasText: code })).toHaveCount(0);
    });

    await test.step("the machine gets its credential", async () => {
        const answer = await page.request.get("/internal/join/requests/self", {
            headers: { Authorization: `Bearer ${key}` },
        });
        expect(answer.ok(), await answer.text()).toBeTruthy();
        expect(await answer.json()).toMatchObject({ state: "approved", pool: POOL });
    });
});

test("a machine that runs only a gateway has its own row with its address and health", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    const token = readFileSync(`${STATE_DIR}/home/secrets/gateway_token`, "utf8").trim();
    const gateway = { Authorization: `Bearer ${token}` };
    const config = await (
        await page.request.get("/internal/gateway/config", { headers: gateway })
    ).json();
    const reported = await page.request.post("/internal/gateway/gateways", {
        headers: gateway,
        data: {
            id: "gateway-edge-e2e",
            host: "edge-e2e",
            version: config.version,
            routes: [],
            bases: [],
            address: "http://edge-e2e:8100",
            zone: "eu-west-1a",
        },
    });
    expect(reported.status(), await reported.text()).toBe(204);
    await page.goto("/infrastructure/machines");
    const row = page.getByRole("row", { name: "edge-e2e" });
    await expect(row.getByText("Gateway", { exact: true })).toBeVisible();
    await expect(row.getByText("http://edge-e2e:8100")).toBeVisible();
    await row.click();
    const sheet = page.getByRole("dialog", { name: "edge-e2e" });
    await expect(sheet.getByText(/^(Healthy|Config behind)$/).first()).toBeVisible();
    await expect(sheet.getByText("eu-west-1a")).toBeVisible();
});

test("a machine's details read hardware, models, usage and jobs in that order", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    await page.goto("/infrastructure/machines");
    await page.getByRole("row").filter({ hasText: "Coordinator" }).first().click();
    const sheet = page.getByRole("dialog");
    const sections = sheet.locator("section[aria-label]");
    await expect(sections.first()).toBeVisible();
    const order = await sections.evaluateAll((found) =>
        found.map((section) => section.getAttribute("aria-label")),
    );
    expect(order.filter((label) => label !== "Problems")).toEqual([
        "Hardware",
        "Models",
        "Usage",
        "Jobs",
    ]);
    await expect(sheet.getByText(/^[0-9a-f]{12}/)).toHaveCount(0);
});
