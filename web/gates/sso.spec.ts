import { type Page, expect, test } from "@playwright/test";

const PASSWORD = process.env.GATE_SSO_PASSWORD ?? "";

const PEOPLE = [
    { user: "alice", email: "alice@corp.test", role: "admin" },
    { user: "bob", email: "bob@corp.test", role: "builder" },
    { user: "carol", email: "carol@corp.test", role: null },
];

async function signInWithKeycloak(page: Page, user: string, password: string) {
    await page.goto("/");
    await page.getByRole("link", { name: "Sign in with Keycloak" }).click();
    await page.locator("#username").fill(user);
    await page.locator("#password").fill(password);
    await page.locator("#kc-login").click();
}

for (const person of PEOPLE) {
    test(`${person.user} signs in with Keycloak and gets ${person.role ?? "no role"}`, async ({
        page,
    }) => {
        await signInWithKeycloak(page, person.user, PASSWORD);
        if (person.role === null) {
            await expect(
                page.getByRole("heading", { name: "Ask an admin for access" }),
            ).toBeVisible();
        } else {
            await expect(page.getByRole("link", { name: "API keys" })).toBeVisible();
            const infrastructure = page.getByRole("link", { name: "Infrastructure" });
            if (person.role === "admin") {
                await expect(infrastructure).toBeVisible();
            } else {
                await expect(infrastructure).toHaveCount(0);
            }
        }
        const answer = await page.request.get("/api/auth/session");
        expect(answer.status()).toBe(200);
        const session = await answer.json();
        expect(session.person.email).toBe(person.email);
        expect(session.person.role).toBe(person.role);
        expect(session.person.source).toBe("oidc");
        expect(session.person.role_locked).toBe(person.role !== null);

        const admin = await page.request.get("/api/settings/encryption");
        expect(admin.status()).toBe(person.role === "admin" ? 200 : 403);
    });
}

test("a wrong password is refused at Keycloak and signs nobody in", async ({ page }) => {
    await signInWithKeycloak(page, "alice", `${PASSWORD}-wrong`);
    await expect(page.locator("#input-error, .kc-feedback-text")).toBeVisible();
    const answer = await page.request.get("/api/auth/session");
    expect((await answer.json()).person).toBeNull();
});
