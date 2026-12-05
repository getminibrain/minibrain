import { expect, test } from "@playwright/test";
import { signedInAdmin } from "./admin";

const FILE = "support_tickets.csv";
const ROWS = [
    "text,label",
    '"<p>My card <b>was charged twice</b>, write to ada@example.com</p>",billing',
    '"<div>I cannot sign in &amp; reset fails, mail grace@example.org</div>",account',
    '"<p>Where is my parcel? Ask bob@example.net</p>",shipping',
    '"<p>Refund the <i>double</i> charge please, eve@example.com</p>",billing',
    '"<p>Password link expired, frank@example.org</p>",account',
    '"<p>The box never arrived, carol@example.net</p>",shipping',
];

test("an uploaded CSV becomes a dataset whose steps strip HTML and scrub emails", async ({
    page,
}) => {
    await signedInAdmin(page.request);
    await page.goto("/data");
    await page.getByLabel("Data file to upload").setInputFiles({
        name: FILE,
        mimeType: "text/csv",
        buffer: Buffer.from(`${ROWS.join("\n")}\n`),
    });

    await test.step("the upload opens New dataset with the file as its source", async () => {
        await expect(page).toHaveURL(/\/data\/datasets\/new\?source=\d+/);
        await expect(page.getByRole("combobox").filter({ hasText: FILE }).first()).toBeVisible();
        await page.getByRole("button", { name: "Accept" }).click();
    });

    await test.step("Strip HTML and Scrub personal data show their effect in Transcripts", async () => {
        await page.getByRole("tab", { name: /^Steps/ }).click();
        await page.getByRole("checkbox", { name: "Strip HTML" }).check();
        await page.getByRole("checkbox", { name: "Scrub personal data" }).check();
        await page.getByRole("combobox", { name: "Email addresses" }).click();
        await page.getByRole("option", { name: "Mask" }).click();
        await page.locator("button[aria-pressed]", { hasText: "Transcripts" }).click();
        await expect(
            page.getByText("My card was charged twice, write to [email address]"),
        ).toBeVisible();
        await expect(page.getByText("Removed HTML from 6 rows")).toBeVisible();
        await expect(page.getByText("Masked 6 email addresses")).toBeVisible();
    });

    await test.step("the saved version records its steps", async () => {
        await page.getByRole("button", { name: "Create dataset" }).click();
        await expect(page).toHaveURL(/\/data\/datasets\/support-tickets/);
        await expect(page.getByText("Strip HTML").first()).toBeVisible();
        await expect(page.getByText("Scrub personal data").first()).toBeVisible();
    });
});
