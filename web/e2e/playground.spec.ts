import { expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

type Target = {
    name: string;
    model_name: string;
    deployed: boolean;
    standing: { state: string; pool: string };
};

test("the Playground says where a model stands and answers one that is not deployed", async ({
    page,
}) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    await demoData(page.request, headers);
    const listed = await (await page.request.get("/api/playground/models")).json();
    const target: Target = listed.targets.find((item: Target) => item.name === base);
    expect(target.deployed).toBe(false);
    const where =
        target.standing.state === "ready"
            ? `Loaded on ${target.standing.pool}`
            : `Loads on your first message · ${target.standing.pool}`;
    await page.goto(`/playground?model=${encodeURIComponent(base)}`);
    await page.locator('[data-slot="chat-model-picker"]').click();
    const option = page.getByRole("option", { name: new RegExp(target.model_name) });
    await expect(option).toContainText(where);
    await expect(
        option.getByRole("link", { name: `Open model page: ${target.model_name}` }),
    ).toHaveAttribute("href", `/models/${encodeURIComponent(base)}`);
    await page.keyboard.press("Escape");
    const message = "Hello from the browser test";
    await page.getByPlaceholder("Type a message").fill(message);
    await page.getByPlaceholder("Type a message").press("Enter");
    await expect(page.getByText(`Answer to: ${message}`)).toBeVisible();
});
