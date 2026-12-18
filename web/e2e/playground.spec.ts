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

test("the Playground shows a label as the model gave it, underscores and all", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const base = await demoBase(page.request, headers);
    const label = "get_disposable_virtual_card";
    await page.route("**/api/playground/models", async (route) => {
        const listed = await (await route.fetch()).json();
        const targets = listed.targets.map((item: Target) =>
            item.name === base ? { ...item, contract: "labels", labels: [label] } : item,
        );
        await route.fulfill({ json: { ...listed, targets } });
    });
    const chunk = {
        id: "label",
        choices: [{ index: 0, delta: { content: label }, finish_reason: "stop" }],
    };
    await page.route("**/api/playground/chat/completions", (route) =>
        route.fulfill({
            contentType: "text/event-stream",
            body: `data: ${JSON.stringify(chunk)}\n\ndata: [DONE]\n\n`,
        }),
    );
    await page.goto(`/playground?model=${encodeURIComponent(base)}`);
    await page.getByPlaceholder("Type a message").fill("Can I get a card for one purchase?");
    await page.getByPlaceholder("Type a message").press("Enter");
    await expect(page.getByText(label, { exact: true })).toBeVisible();
    await page.unrouteAll({ behavior: "ignoreErrors" });
});
