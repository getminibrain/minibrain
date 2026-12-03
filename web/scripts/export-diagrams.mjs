import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const FOLDER = new URL("../../docs/diagrams/", import.meta.url);
const FONT = "Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif";
const FILES = { one: "one-machine", hybrid: "local-main-remote-gpus", production: "production" };

const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto(new URL("topology.html", FOLDER).href);
for (const theme of ["light", "dark"]) {
    await page.evaluate((name) => document.documentElement.setAttribute("data-theme", name), theme);
    for (const [shape, name] of Object.entries(FILES)) {
        const svg = await page.evaluate(
            ([id, font]) =>
                render(id, "none", null, { ...palette(), body: font, mono: font }, false, true),
            [shape, FONT],
        );
        const file = new URL(`${name}${theme === "dark" ? "-dark" : ""}.svg`, FOLDER);
        writeFileSync(fileURLToPath(file), `${svg}\n`);
    }
}
await browser.close();
