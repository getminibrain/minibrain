import { type APIRequestContext, expect } from "@playwright/test";
import { setupLink } from "./install";

export const ADMIN = { email: "admin@example.com", password: "correct horse battery staple" };

type Csrf = Record<string, string>;
type Row = { key: string; availability: { state: string } };
type Entry = { id: string; variants: { id: string }[] };

export async function signedInAdmin(request: APIRequestContext): Promise<Csrf> {
    const token = new URLSearchParams(new URL(setupLink()).hash.slice(1)).get("token");
    let found = await request.post("/api/auth/setup", { data: { token, ...ADMIN } });
    if (!found.ok()) found = await request.post("/api/auth/login", { data: ADMIN });
    expect(found.ok(), await found.text()).toBeTruthy();
    return { "x-csrf-token": (await found.json()).csrf_token };
}

async function baseAvailable(request: APIRequestContext, key: string): Promise<boolean> {
    const rows: Row[] = await (await request.get("/api/models")).json();
    return rows.some((row) => row.key === key && row.availability.state === "available");
}

export async function demoBase(request: APIRequestContext, headers: Csrf): Promise<string> {
    const catalog = await (await request.get("/api/catalog")).json();
    const key: string = catalog.demo_base;
    if (!(await baseAvailable(request, key))) {
        const entry: Entry = catalog.entries.find((item: Entry) => item.id === key);
        const data = { variant: entry.variants[0].id, accept_license: true };
        await request.post(`/api/catalog/${key}/download`, { headers, data });
        await expect.poll(() => baseAvailable(request, key), { timeout: 60_000 }).toBe(true);
    }
    return key;
}

export async function demoData(request: APIRequestContext, headers: Csrf): Promise<void> {
    const added = await request.post("/api/demo-data", { headers, data: {} });
    expect(added.ok(), await added.text()).toBeTruthy();
}
