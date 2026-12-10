import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";
import { expectProblems, noPosts } from "./forms";

test("an empty sign-in form shows the kit's errors, not the browser's", async ({
    page,
    browser,
    baseURL,
}) => {
    await signedInAdmin(page.request);
    const context = await browser.newContext({ baseURL });
    const visitor = await context.newPage();
    await visitor.goto("/");
    const sent = noPosts(visitor, "/api/auth/login");
    await visitor.getByRole("button", { name: "Sign in", exact: true }).click();
    await expectProblems(visitor, ["Enter your email", "Enter your password"]);
    await expect(visitor.getByLabel("Email")).toBeFocused();
    await visitor.getByLabel("Email").fill("someone");
    await expectProblems(visitor, ["Enter an email like name@example.com"]);
    await expect(visitor.getByText("Enter your email", { exact: true })).toHaveCount(0);
    expect(sent()).toBe(0);
    await context.close();
});

test("inviting with no email says to enter one", async ({ page }) => {
    await signedInAdmin(page.request);
    await page.goto("/settings/accounts");
    await page.getByRole("button", { name: "Invite person" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Invite person" });
    const sent = noPosts(page, "/api/accounts");
    await dialog.getByRole("button", { name: "Invite" }).click();
    await expectProblems(dialog, ["Enter their email"]);
    await expect(dialog.getByLabel("Email")).toBeFocused();
    expect(sent()).toBe(0);
});
