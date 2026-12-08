import { randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";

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
