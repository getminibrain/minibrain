import { type Locator, type Page, expect } from "@playwright/test";

export async function expectProblems(scope: Page | Locator, problems: string[]): Promise<void> {
    for (const problem of problems) {
        const message = scope.getByText(problem, { exact: true });
        await expect(message).toBeVisible();
        await expect(message.locator("xpath=..")).toHaveClass(/text-destructive/);
        const id = await message.getAttribute("id");
        await expect(scope.locator(`[aria-describedby="${id}"]`)).toHaveAttribute(
            "aria-invalid",
            "true",
        );
    }
    await expect(scope.locator("form").first()).toHaveJSProperty("noValidate", true);
}

export function noPosts(page: Page, path: string): () => number {
    let count = 0;
    page.on("request", (request) => {
        if (request.method() === "POST" && new URL(request.url()).pathname === path) {
            count += 1;
        }
    });
    return () => count;
}
