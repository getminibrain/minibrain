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
    const bar = page.getByRole("toolbar", { name: "Rows and steps" });
    const answer = bar.getByRole("button", { name: "Answer: label" });

    await test.step("the upload opens New dataset with the file as its source", async () => {
        await expect(page).toHaveURL(/\/data\/datasets\/new\?source=\d+/);
        await expect(bar.getByRole("button", { name: `Source: ${FILE}` })).toBeVisible();
        await expect(bar.getByRole("button", { name: "Input: text" })).toBeVisible();
        await expect(answer).toBeVisible();
    });

    await test.step("SQL carries the columns over, and Auto takes them back", async () => {
        const mode = (name: string) => page.getByRole("radio", { name, exact: true });
        await mode("SQL").click();
        await mode("Auto").click();
        await expect(answer).toBeVisible();
        await expect(page.getByRole("dialog")).toHaveCount(0);
        await mode("SQL").click();
        await expect(page.getByRole("textbox", { name: "SQL" })).toContainText("support_tickets");
        await expect(answer).toHaveCount(0);
        await mode("Auto").click();
        await expect(answer).toBeVisible();
    });

    await test.step("Strip HTML and Scrub personal data show their effect in Transcripts", async () => {
        const side = page.getByRole("complementary", { name: "Side panel" });
        await side.getByRole("tab", { name: "Steps" }).click();
        await side.getByRole("checkbox", { name: "Strip HTML" }).check();
        await side.getByRole("checkbox", { name: "Scrub" }).check();
        await side.getByRole("combobox", { name: "Email addresses" }).click();
        await page.getByRole("option", { name: "Mask" }).click();
        await side.getByRole("tab", { name: /^Overview/ }).click();
        await expect(side.getByRole("region", { name: "Overview" })).toContainText("Strips HTML");
        await side.getByRole("tab", { name: "Transcripts" }).click();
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
