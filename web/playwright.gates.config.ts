import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
    testDir: "gates",
    timeout: 60_000,
    expect: { timeout: 15_000 },
    fullyParallel: false,
    workers: 1,
    retries: 0,
    forbidOnly: Boolean(process.env.CI),
    reporter: "list",
    outputDir: process.env.GATE_PLAYWRIGHT_OUTPUT ?? "test-results",
    use: {
        baseURL: process.env.GATE_BASE_URL,
        trace: "retain-on-failure",
        screenshot: "only-on-failure",
    },
    projects: [
        {
            name: "chromium",
            use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
        },
    ],
});
