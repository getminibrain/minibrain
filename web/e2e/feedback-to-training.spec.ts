import { type APIRequestContext, expect, test } from "@playwright/test";
import { demoBase, demoData, signedInAdmin } from "./admin";

const MODEL = { name: "Feedback loop", preset: "classify", dataset: "demo-card-payments" };
const PAIRS = 20;
const LABELS = ["refund_missing", "payment_pending", "refund_request", "extra_charge"];

type Csrf = Record<string, string>;
type Version = { number: number; status: string };

async function versions(request: APIRequestContext, slug: string): Promise<Version[]> {
    return (await request.get(`/api/models/${slug}/versions`)).json();
}

async function ready(request: APIRequestContext, slug: string, number: number) {
    await expect
        .poll(
            async () =>
                (await versions(request, slug)).find((item) => item.number === number)?.status,
            {
                timeout: 60_000,
            },
        )
        .toBe("ready");
}

async function correction(request: APIRequestContext, secret: string, slug: string, index: number) {
    const headers = { Authorization: `Bearer ${secret}` };
    const content = `card question ${index}: my plans changed, what can I do`;
    const body = { model: slug, messages: [{ role: "user", content }] };
    let reply = await request.post("/v1/chat/completions", { headers, data: body });
    await expect
        .poll(
            async () => {
                reply = await request.post("/v1/chat/completions", { headers, data: body });
                return reply.status();
            },
            { timeout: 30_000 },
        )
        .toBe(200);
    const rating = {
        model: slug,
        response_id: (await reply.json()).id,
        rating: "down",
        input: content,
        correction: LABELS[index % LABELS.length],
    };
    const sent = await request.post("/v1/feedback", { headers, data: rating });
    expect(sent.ok(), await sent.text()).toBeTruthy();
    return (await sent.json()).id as number;
}

async function liveModel(request: APIRequestContext, headers: Csrf): Promise<[string, string]> {
    const base = await demoBase(request, headers);
    await demoData(request, headers);
    const made = await request.post("/api/models", {
        headers,
        data: { base_model: base, ...MODEL },
    });
    expect(made.ok(), await made.text()).toBeTruthy();
    const slug: string = (await made.json()).slug;
    await ready(request, slug, 0);
    await request.post(`/api/models/${slug}/versions/0/promote`, { headers, data: {} });
    const kept = await request.put(`/api/models/${slug}/request-bodies`, {
        headers,
        data: { kept: true },
    });
    expect(kept.ok(), await kept.text()).toBeTruthy();
    const key = await request.post("/api/keys", {
        headers,
        data: { name: "Feedback app", models: [{ kind: "custom", key: slug }] },
    });
    return [slug, (await key.json()).secret];
}

test("accepted corrections become preference pairs that train a DPO version", async ({ page }) => {
    const headers = await signedInAdmin(page.request);
    const [slug, secret] = await liveModel(page.request, headers);
    const sent: number[] = [];
    for (let index = 0; index < PAIRS; index++) {
        sent.push(await correction(page.request, secret, slug, index));
    }
    for (const id of sent.slice(1)) {
        const accepted = await page.request.post(`/api/feedback/${id}/review`, {
            headers,
            data: { decision: "accept" },
        });
        expect(accepted.ok(), await accepted.text()).toBeTruthy();
    }

    await test.step("a reviewer accepts the last correction in the review queue", async () => {
        await page.goto(`/feedback?item=${sent[0]}`);
        await page.getByRole("button", { name: /^Accept A$/ }).click();
        await expect
            .poll(
                async () =>
                    (await (await page.request.get(`/api/feedback/${sent[0]}`)).json()).status,
                {
                    timeout: 15_000,
                },
            )
            .toBe("accepted");
    });

    await test.step("DPO trains on the pairs and the version names its method", async () => {
        await page.goto(`/models/${slug}/train?method=dpo`);
        await expect(page.getByRole("radio", { name: /Preference \(DPO\)/ })).toBeChecked();
        const before = (await versions(page.request, slug)).length;
        await page.getByRole("button", { name: /^Train v\d+$/ }).click();
        await expect.poll(async () => (await versions(page.request, slug)).length).toBe(before + 1);
        const number = Math.max(...(await versions(page.request, slug)).map((item) => item.number));
        await ready(page.request, slug, number);
        await page.goto(`/models/${slug}/versions/${number}`);
        await expect(page.getByText("Trained · Preference tuning (DPO)")).toBeVisible();
    });
});
