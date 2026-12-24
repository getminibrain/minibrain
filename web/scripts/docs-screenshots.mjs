import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const REPO = fileURLToPath(new URL("../..", import.meta.url));
const OUT = join(REPO, "docs/assets/screenshots");
const VIEWPORT = { width: 1440, height: 900 };
const SCALE = 2;
const WEBP_QUALITY = 0.86;
const THEMES = ["light", "dark"];
const GIB = 1024 ** 3;
const TB = 1000 ** 4;
const WAIT_MS = 300_000;
const SETTLE_MS = 600;
const SHOWN_ORIGIN = "http://127.0.0.1:8000";
const SHOWN_HOME = "/var/lib/minibrain";
const HERO_VIEWPORT = { width: 1360, height: 850 };
const HERO_FRAME = { x: 69, y: 164, width: 1462, height: 915, radius: 22 };
const TALL_VIEWPORT = { width: 1440, height: 1240 };
const ROOM = 20;
const SETUP_ROOM = 48;
const RING_WIDTH = 2;
const RING_OFFSET = 3;

const ADMIN = {
    name: "Alex Morgan",
    email: "alex@example.com",
    password: "correct horse battery staple",
};
const BASE_MODEL = "qwen3-0.6b";
const MAIN_POOL = "local";
const GPU_POOL = "a100";
const PRICES = { currency: "USD", hourly: { [MAIN_POOL]: 1.1, [GPU_POOL]: 3.4 } };

const L40S = { name: "NVIDIA L40S", memory_bytes: 48 * GIB };
const A100 = { name: "NVIDIA A100-SXM4-80GB", memory_bytes: 80 * GIB };

function machine(host, cpus, ramGib, gpus, load) {
    const memory = gpus.reduce((sum, gpu) => sum + gpu.memory_bytes, 0);
    return {
        host,
        hardware: {
            system: "linux",
            arch: "x86_64",
            cpu_count: cpus,
            ram_bytes: ramGib * GIB,
            accelerator: "cuda",
            accelerator_name: gpus[0].name,
            usable_bytes: memory,
            gpus,
            engines: ["sglang", "vllm", "transformers"],
        },
        metrics: {
            gpus: gpus.map((gpu, index) => ({
                index,
                memory_used_bytes: Math.round(gpu.memory_bytes * load.gpu),
                memory_total_bytes: gpu.memory_bytes,
                utilization: Math.round(load.gpu * 80),
            })),
            ram_used_bytes: Math.round(ramGib * GIB * load.ram),
            ram_total_bytes: ramGib * GIB,
            cpu_percent: load.cpu,
            disks: [
                {
                    path: "/var/lib/minibrain",
                    mount: "/var/lib/minibrain",
                    total_bytes: 2 * TB,
                    free_bytes: Math.round(2 * TB * (1 - load.disk)),
                    minibrain_bytes: Math.round(2 * TB * load.disk * 0.8),
                    cache_bytes: Math.round(2 * TB * load.disk * 0.2),
                },
            ],
        },
        disk: {
            total: 2 * TB,
            used: Math.round(2 * TB * load.disk),
            free: Math.round(2 * TB * (1 - load.disk)),
        },
    };
}

const MAIN_MACHINE = machine("gpu-01", 32, 128, [L40S, L40S], {
    gpu: 0.42,
    ram: 0.33,
    cpu: 18,
    disk: 0.29,
});
const GPU_MACHINES = [
    machine("a100-01", 64, 512, [A100, A100], { gpu: 0.61, ram: 0.22, cpu: 41, disk: 0.37 }),
    machine("a100-02", 64, 512, [A100, A100], { gpu: 0.08, ram: 0.06, cpu: 3, disk: 0.12 }),
];

const CARDS = { name: "Card support", slug: "card-support", dataset: "demo-card-payments" };
const BANKING = { name: "Banking support", slug: "banking-support", dataset: "demo-banking77" };
const INVOICES = { name: "Invoice fields", slug: "invoice-fields", dataset: "demo-invoice-fields" };
const POLICIES = { name: "Policy answers", slug: "policy-answers" };

const TEAM = [
    ["Ana Lopes", "builder"],
    ["Bo Chen", "viewer"],
    ["Cid Novak", "admin"],
    ["Dee Okafor", "builder"],
];
const POLICY_EXAMPLES = [
    [
        "How many days of annual leave do I get?",
        "You get 25 days of paid annual leave a year, plus the 8 public holidays [1].",
    ],
    [
        "How many unused leave days can I carry over?",
        "You can carry up to 5 unused days into the next leave year [1].",
    ],
    [
        "When must carried-over days be used?",
        "Carried-over days must be used by 31 March, or they are lost [1].",
    ],
    [
        "How much notice do I give for a week off?",
        "For three days or more, give at least two weeks' notice [1].",
    ],
    [
        "Who approves my leave?",
        "Your manager approves or declines it within three working days [1].",
    ],
    [
        "When does the workshop close for the holidays?",
        "The workshop closes between Christmas Day and New Year's Day [1].",
    ],
];

const CARDS_FEEDBACK = [
    {
        input: "my money never came back after i returned the jacket",
        correction: "refund_missing",
        comment: "Returned it, still waiting",
    },
    {
        input: "i want to send this back and get my cash",
        correction: "refund_request",
        comment: null,
    },
    {
        input: "i never made this purchase",
        correction: "payment_not_recognised",
        comment: "Asks who made a payment",
    },
    { input: "the till said no when i tapped", correction: "payment_declined", comment: null },
    {
        input: "the shop took a euro more than the price",
        correction: "extra_charge",
        comment: "One payment, a wrong amount",
    },
    {
        input: "is this still going through",
        correction: null,
        comment: "Not sure which label fits",
    },
];

const POLICY_CALLS = [
    "How many days can I carry over?",
    "What is the mileage rate?",
    "How much sick pay do I get?",
    "Can I work from home on Fridays?",
    "How long is paid parental leave?",
    "When do I need a receipt for expenses?",
];

const CARDS_CALL_COUNT = 360;
const POLICY_CALL_COUNT = 45;
const PARALLEL_CALLS = 6;
const TRAFFIC_HOURS = 23.5;
const ASKED = "How many days of leave can I carry over into next year?";
const REVIEWED = CARDS_FEEDBACK[0].input;

function freePort() {
    return new Promise((resolve, reject) => {
        const server = createServer();
        server.on("error", reject);
        server.listen(0, "127.0.0.1", () => {
            const { port } = server.address();
            server.close(() => resolve(port));
        });
    });
}

async function until(what, check, timeout = WAIT_MS) {
    const deadline = Date.now() + timeout;
    for (;;) {
        const found = await check();
        if (found) return found;
        if (Date.now() > deadline) throw new Error(`timed out waiting for ${what}`);
        await new Promise((resolve) => setTimeout(resolve, 500));
    }
}

function build(dist) {
    execFileSync(
        "pnpm",
        ["exec", "vite", "build", "--outDir", dist, "--emptyOutDir", "--logLevel", "error"],
        {
            cwd: join(REPO, "web"),
            stdio: "inherit",
        },
    );
}

async function startServer(folder) {
    const port = await freePort();
    const dist = join(folder, "dist");
    const machineFile = join(folder, "machine.json");
    build(dist);
    writeFileSync(machineFile, JSON.stringify(MAIN_MACHINE));
    const args = [
        "run",
        "python",
        "scripts/e2e_server.py",
        "--port",
        String(port),
        "--state",
        join(folder, "state"),
    ];
    const server = spawn("uv", [...args, "--web-dist", dist, "--machine", machineFile], {
        cwd: REPO,
        detached: true,
        stdio: ["ignore", "inherit", "inherit"],
    });
    const base = `http://127.0.0.1:${port}`;
    await until(
        "the server",
        async () => (await fetch(`${base}/readyz`).catch(() => null))?.ok,
        300_000,
    );
    return {
        base,
        setupLink: readFileSync(join(folder, "state", "setup-link"), "utf8").trim(),
        home: join(folder, "state", "home"),
        stop: () => process.kill(-server.pid, "SIGTERM"),
    };
}

function client(context) {
    let csrf = null;
    return async (method, path, body, headers = {}) => {
        if (csrf === null && method !== "GET") {
            csrf = (await (await context.request.get("/api/auth/session")).json()).csrf_token;
        }
        const response = await context.request.fetch(path, {
            method,
            data: body,
            headers: method === "GET" ? headers : { "X-CSRF-Token": csrf, ...headers },
        });
        const text = await response.text();
        if (!response.ok()) throw new Error(`${method} ${path}: ${response.status()} ${text}`);
        return text ? JSON.parse(text) : null;
    };
}

async function createAdmin(page, setupLink) {
    await page.goto(setupLink);
    await page.getByLabel("Email").fill(ADMIN.email);
    await page.getByLabel("Password", { exact: true }).fill(ADMIN.password);
    await page.getByLabel("Password again").fill(ADMIN.password);
    await page.getByRole("button", { name: "Create admin account" }).click();
    await page.getByRole("heading", { name: "Home", level: 1 }).waitFor();
}

async function versionsOf(api, slug) {
    return Object.fromEntries(
        (await api("GET", `/api/models/${slug}/versions`)).map((item) => [item.number, item]),
    );
}

async function scored(api, slug, number) {
    return until(`${slug} v${number} to be scored`, async () => {
        const found = (await versionsOf(api, slug))[number];
        if (found?.status === "failed") throw new Error(`${slug} v${number} failed`);
        return found?.status === "ready" && found;
    });
}

async function downloadBase(api) {
    const { entries } = await api("GET", "/api/catalog");
    const variant = entries.find((entry) => entry.id === BASE_MODEL).variants[0].id;
    await api("POST", `/api/catalog/${BASE_MODEL}/download`, { variant, accept_license: true });
    await until("the base model", async () => {
        const rows = await api("GET", "/api/models");
        return rows.some((row) => row.key === BASE_MODEL && row.availability.state === "available");
    });
}

async function createModel(api, body) {
    return api("POST", "/api/models", { base_model: BASE_MODEL, ...body });
}

async function trainAndScore(api, slug) {
    const started = await api("POST", `/api/models/${slug}/versions`, { kind: "lora" });
    return scored(api, slug, started.number);
}

async function syncedIndex(api, slug) {
    const sources = await api("GET", "/api/sources");
    const policies = sources.find((source) => source.filename === "demo_hr_policies.jsonl");
    await api("POST", `/api/models/${slug}/index/sources`, {
        kind: "table",
        source_id: policies.id,
        text: "text",
        title: "title",
        key: "file",
    });
    await api("POST", `/api/models/${slug}/index/sync`, { accept_license: true });
    return until(`${slug}'s index`, async () => {
        const index = await api("GET", `/api/models/${slug}/index`);
        if (index.sync_error) throw new Error(index.sync_error);
        return index.documents > 0 && index.job?.status === "succeeded" && index;
    });
}

async function key(api, name, slugs) {
    const made = await api("POST", "/api/keys", {
        name,
        models: slugs.map((slug) => ({ kind: "custom", key: slug })),
    });
    return made.secret;
}

async function call(api, secret, model, content) {
    const headers = { Authorization: `Bearer ${secret}` };
    return api(
        "POST",
        "/v1/chat/completions",
        { model, messages: [{ role: "user", content }] },
        headers,
    );
}

function cardMessages() {
    const lines = readFileSync(join(REPO, "demo_data/demo_card_payments.jsonl"), "utf8")
        .trim()
        .split("\n");
    return lines.map((line) => JSON.parse(line).message);
}

function cycled(items, count) {
    return Array.from({ length: count }, (_, index) => items[(index * 7) % items.length]);
}

function interleaved(many, few) {
    const every = Math.ceil(many.length / few.length);
    return many.flatMap((item, index) =>
        index % every === 0 ? [few[index / every], item] : [item],
    );
}

async function traffic(api, calls) {
    for (let start = 0; start < calls.length; start += PARALLEL_CALLS) {
        const batch = calls.slice(start, start + PARALLEL_CALLS);
        await Promise.all(
            batch.map(([secret, model, content]) => call(api, secret, model, content)),
        );
    }
}

async function feedback(api, secret) {
    for (const sent of CARDS_FEEDBACK) {
        const reply = await call(api, secret, CARDS.slug, sent.input);
        const body = { model: CARDS.slug, response_id: reply.id, rating: "down", ...sent };
        await api("POST", "/v1/feedback", body, { Authorization: `Bearer ${secret}` });
    }
}

async function seed(api) {
    await api("PATCH", "/api/me", { name: ADMIN.name });
    for (const [name, role] of TEAM) {
        const email = `${name.split(" ")[0].toLowerCase()}@example.com`;
        await api("POST", "/api/accounts", { email, name, role });
    }
    await api("PUT", "/api/compute/prices", PRICES);
    await downloadBase(api);
    await api("POST", "/api/demo-data", {});

    await createModel(api, { name: CARDS.name, preset: "classify", dataset: CARDS.dataset });
    await createModel(api, { name: BANKING.name, preset: "classify", dataset: BANKING.dataset });
    await createModel(api, { name: INVOICES.name, preset: "extract", dataset: INVOICES.dataset });
    const examples = POLICY_EXAMPLES.map(([input, expected]) => ({ input, expected }));
    await createModel(api, { name: POLICIES.name, preset: "answer", test_examples: examples });
    await syncedIndex(api, POLICIES.slug);

    await scored(api, CARDS.slug, 0);
    await trainAndScore(api, CARDS.slug);
    await api("PUT", `/api/models/${CARDS.slug}/target`, { target: 0.85 });
    await api("POST", `/api/models/${CARDS.slug}/versions/1/promote`, {});
    await api("PUT", `/api/models/${CARDS.slug}/request-bodies`, { kept: true });
    await scored(api, BANKING.slug, 0);
    await trainAndScore(api, BANKING.slug);
    await scored(api, INVOICES.slug, 0);
    await scored(api, POLICIES.slug, 0);
    await api("POST", `/api/models/${POLICIES.slug}/versions/0/promote`, {});

    const cardsKey = await key(api, "cards-app", [CARDS.slug]);
    const intranetKey = await key(api, "intranet", [POLICIES.slug]);
    await key(api, "support-tools", [BANKING.slug, INVOICES.slug]);
    const messages = cardMessages();
    await until("the gateway to know the keys", async () =>
        call(api, cardsKey, CARDS.slug, messages[0]).catch(() => null),
    );
    const asked = cycled(messages, CARDS_CALL_COUNT).map((content) => [
        cardsKey,
        CARDS.slug,
        content,
    ]);
    const policies = cycled(POLICY_CALLS, POLICY_CALL_COUNT).map((content) => [
        intranetKey,
        POLICIES.slug,
        content,
    ]);
    await traffic(api, interleaved(asked, policies));
    await feedback(api, cardsKey);
    await api("POST", "/e2e/backdate", { hours: TRAFFIC_HOURS });
}

async function joinGpuPool(api) {
    const token = await api("POST", "/api/compute/join-tokens", { pool: GPU_POOL });
    await api("PUT", `/api/compute/pools/${GPU_POOL}/settings`, {
        description: "Training runs and the larger models",
        workloads: ["training", "serving"],
    });
    return token.secret;
}

async function registerGpuMachines(api, secret) {
    const pools = await api("GET", "/api/compute/pools");
    const { versions } = pools.find((pool) => pool.name === MAIN_POOL).nodes[0];
    for (const found of GPU_MACHINES) {
        const body = {
            id: `docs-${found.host}`,
            host: found.host,
            kinds: ["train", "eval"],
            gpus: found.hardware.gpus.length,
            pool: GPU_POOL,
            hardware: { ...found.hardware, versions },
            metrics: found.metrics,
        };
        const headers = {
            Authorization: `Bearer ${secret}`,
            "X-Minibrain-Version": versions.minibrain,
        };
        await api("POST", "/internal/worker/register", body, headers);
    }
}

async function serving(api, secret, name) {
    return until(`${name} to serve`, async () => {
        await registerGpuMachines(api, secret);
        const row = (await api("GET", "/api/models")).find((found) => found.name === name);
        return row?.deployment.state === "running";
    });
}

async function settle(page) {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(SETTLE_MS);
}

async function boxOf(locator) {
    await locator.first().waitFor();
    return locator.first().boundingBox();
}

function mainArea(page) {
    return boxOf(page.locator("main"));
}

async function mainDownTo(page, locator, margin = 24) {
    const main = await mainArea(page);
    const end = await boxOf(locator);
    return { ...main, height: Math.min(main.height, end.y + end.height + margin - main.y) };
}

async function scrollToTop(page, locator, margin = 24) {
    const top = (await boxOf(locator)).y - margin;
    await page.locator("main").evaluate((main, by) => main.scrollBy(0, by), top);
}

async function clampedTo(page, box, margin = ROOM) {
    const main = await mainArea(page);
    const left = Math.max(main.x, box.x - margin);
    const top = Math.max(main.y, box.y - margin);
    const right = Math.min(main.x + main.width, box.x + box.width + margin);
    const bottom = Math.min(main.y + main.height, box.y + box.height + margin);
    return { x: left, y: top, width: right - left, height: bottom - top };
}

async function around(page, locator, margin = ROOM) {
    await scrollToTop(page, locator, margin);
    return clampedTo(page, await boxOf(locator), margin);
}

async function aroundAll(page, locators, margin = ROOM) {
    await scrollToTop(page, locators[0], margin);
    const boxes = await Promise.all(locators.map(boxOf));
    const left = Math.min(...boxes.map((box) => box.x));
    const top = Math.min(...boxes.map((box) => box.y));
    const right = Math.max(...boxes.map((box) => box.x + box.width));
    const bottom = Math.max(...boxes.map((box) => box.y + box.height));
    return clampedTo(page, { x: left, y: top, width: right - left, height: bottom - top }, margin);
}

async function plainBackdrop(page) {
    await page.evaluate(() => {
        for (const element of document.querySelectorAll("body *")) {
            if (getComputedStyle(element).position !== "fixed") continue;
            const dialog = '[role="dialog"]';
            if (element.closest(dialog) || element.querySelector(dialog)) continue;
            const box = element.getBoundingClientRect();
            if (box.width < window.innerWidth || box.height < window.innerHeight) continue;
            element.style.background = "var(--background)";
            element.style.backdropFilter = "none";
        }
    });
}

async function aroundDialog(page, dialog, margin = ROOM) {
    const box = await boxOf(dialog);
    await plainBackdrop(page);
    const { width, height } = page.viewportSize();
    const left = Math.max(0, box.x - margin);
    const top = Math.max(0, box.y - margin);
    const right = Math.min(width, box.x + box.width + margin);
    const bottom = Math.min(height, box.y + box.height + margin);
    return { x: left, y: top, width: right - left, height: bottom - top };
}

function formRow(page, label) {
    return page
        .locator("main")
        .getByText(label, { exact: true })
        .first()
        .locator("xpath=ancestor-or-self::*[parent::*[contains(@class, 'grid')]][1]");
}

async function formRowArea(page, label, margin = ROOM) {
    const name = formRow(page, label);
    return aroundAll(page, [name, name.locator("xpath=following-sibling::*[1]")], margin);
}

async function ring(locator) {
    await locator.first().waitFor();
    await locator.first().evaluate(
        (element, [width, offset]) => {
            element.style.outline = `${width}px solid var(--primary)`;
            element.style.outlineOffset = `${offset}px`;
            if (getComputedStyle(element).borderRadius === "0px") {
                element.style.borderRadius = "var(--radius-md, 4px)";
            }
            if (element.tagName === "LABEL") element.style.width = "fit-content";
        },
        [RING_WIDTH, RING_OFFSET],
    );
}

async function shownHome(page, home) {
    await page.evaluate(
        ([from, to]) => {
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                node.nodeValue = node.nodeValue.replaceAll(from, to);
            }
        },
        [home, SHOWN_HOME],
    );
}

function heading(page, name) {
    return page.getByRole("heading", { name, exact: true });
}

async function webp(encoder, png) {
    const data = await encoder.evaluate(
        async ([source, quality]) => {
            const image = new Image();
            image.src = `data:image/png;base64,${source}`;
            await image.decode();
            const canvas = document.createElement("canvas");
            canvas.width = image.naturalWidth;
            canvas.height = image.naturalHeight;
            canvas.getContext("2d").drawImage(image, 0, 0);
            return canvas.toDataURL("image/webp", quality).split(",")[1];
        },
        [png.toString("base64"), WEBP_QUALITY],
    );
    return Buffer.from(data, "base64");
}

async function pickBase(page) {
    await page.getByRole("button", { name: "Base" }).click();
    await page.getByRole("combobox", { name: "Search base models" }).fill("Qwen3 0.6B");
    await page.getByRole("option", { name: /^Qwen3 0\.6B/ }).click();
}

async function pickDataset(page, name) {
    await page.getByRole("button", { name: "Dataset" }).click();
    await page.getByRole("option", { name: new RegExp(`^${name}`) }).click();
}

async function connectDialog(page) {
    await page.getByRole("button", { name: "Use" }).click();
    await page.getByRole("menuitem", { name: "Connect" }).click();
    return page.getByRole("dialog");
}

function panel(page, name) {
    return page
        .locator("main section")
        .filter({ has: page.getByRole("heading", { name: new RegExp(`^${name}`), level: 2 }) })
        .first();
}

const SCREENS = [
    {
        name: "hero",
        path: `/models/${CARDS.slug}`,
        viewport: HERO_VIEWPORT,
        async show(page) {
            await heading(page, "Versions").waitFor();
            await page.getByText("94.0%").first().waitFor();
            return null;
        },
    },
    {
        name: "home",
        path: "/",
        async show(page) {
            await page.getByText("From data to an app").waitFor();
            return mainDownTo(page, page.getByRole("table").first());
        },
    },
    {
        name: "discover",
        path: "/discover",
        async show(page) {
            await page.getByText("Qwen3 0.6B").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "models-list",
        path: "/models",
        async show(page) {
            await page.getByText(CARDS.name).first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "connect",
        path: `/models/${CARDS.slug}`,
        async show(page) {
            const dialog = await connectDialog(page);
            await dialog.getByRole("tab", { name: "API" }).waitFor();
            await ring(dialog.getByRole("button", { name: "Create a key" }));
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "connect-agent",
        path: "/api-keys",
        async show(page) {
            await page.getByRole("button", { name: "Connect an agent" }).click();
            const dialog = page.getByRole("dialog", { name: "Connect an agent" });
            await ring(dialog.getByRole("button", { name: "Create a key for Claude Code" }));
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "train-parameters",
        path: `/models/${BANKING.slug}/train`,
        async show(page) {
            await page.getByText("Starts now").waitFor();
            await page.getByRole("button", { name: "Show parameters" }).click();
            const training = panel(page, "Training");
            await scrollToTop(page, training);
            return boxOf(training);
        },
    },
    {
        name: "reference-models",
        path: "/settings/reference-models",
        async show(page) {
            await page.getByRole("button", { name: "Add reference model" }).first().click();
            const dialog = page.getByRole("dialog");
            await dialog.getByRole("textbox", { name: "Name" }).fill("GPT-5 mini");
            await dialog.getByRole("textbox", { name: "Model ID" }).fill("gpt-5-mini");
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "extract-output",
        path: "/models/new",
        async show(page) {
            await pickBase(page);
            await pickDataset(page, "Demo invoice fields");
            await page.getByText("JSON fields").first().waitFor();
            await page.getByRole("textbox", { name: "Name", exact: true }).fill("Invoice reader");
            return formRowArea(page, "Output");
        },
    },
    {
        name: "sql-database",
        path: "/models/new",
        async show(page) {
            await pickBase(page);
            await pickDataset(page, "Demo shop questions");
            await page.getByText("SQL query").first().waitFor();
            await page.getByRole("textbox", { name: "Name", exact: true }).fill("Shop questions");
            return formRowArea(page, "Output");
        },
    },
    {
        name: "add-machine",
        path: "/infrastructure/machines",
        async show(page) {
            await page.getByRole("button", { name: "Add machine" }).first().click();
            const dialog = page.getByRole("dialog");
            await dialog.getByRole("combobox", { name: "Pool" }).click();
            await page.getByRole("option", { name: GPU_POOL, exact: true }).click();
            await dialog.getByRole("button", { name: "Continue" }).click();
            await dialog.getByText("minibrain worker").first().waitFor();
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "storage",
        path: "/infrastructure/storage",
        async show(page) {
            await page.getByText("Disks on the coordinator").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "settings-compute",
        path: "/settings/compute",
        async show(page) {
            await heading(page, "Compute").first().waitFor();
            return around(page, panel(page, "GPUs"));
        },
    },
    {
        name: "settings-storage",
        path: "/settings/storage",
        async show(page) {
            await page.getByRole("radio", { name: /S3-compatible bucket/ }).click();
            await page.locator("#s3-endpoint").fill("https://minio.internal:9000");
            await page.locator("#s3-bucket").fill("ml-artifacts");
            const s3 = page.getByRole("radio", { name: /S3-compatible bucket/ });
            await ring(page.locator("main label").filter({ has: s3 }));
            return around(page, panel(page, "Where artifacts live"));
        },
    },
    {
        name: "this-install",
        path: "/settings/install",
        async show(page) {
            await heading(page, "This install").first().waitFor();
            return around(page, panel(page, "Software"));
        },
    },
    {
        name: "whats-new",
        path: "/#whats-new",
        async show(page) {
            const dialog = page.getByRole("dialog");
            await dialog.getByRole("heading").first().waitFor();
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "settings-accounts",
        path: "/settings/accounts",
        async show(page) {
            await page.getByText(TEAM[0][0]).first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "audit-log",
        path: "/settings/audit",
        async show(page) {
            await page.getByRole("table").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "encryption",
        path: "/settings/encryption",
        async show(page) {
            await heading(page, "Encryption").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "observability",
        path: "/settings/observability",
        async show(page) {
            await heading(page, "Observability").first().waitFor();
            return around(page, panel(page, "OpenTelemetry export"));
        },
    },
    {
        name: "jobs",
        path: "/jobs",
        async show(page) {
            await page.getByRole("table").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "request-logs",
        path: "/settings/request-logs",
        async show(page) {
            await heading(page, "Request logs").first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "model-monitoring",
        path: `/models/${CARDS.slug}/monitoring`,
        async show(page) {
            await page.getByRole("heading", { name: "Traffic" }).first().waitFor();
            return mainArea(page);
        },
    },
    {
        name: "add-model",
        path: "/models/new",
        viewport: TALL_VIEWPORT,
        async show(page) {
            await page.getByRole("button", { name: "Base" }).click();
            await page.getByRole("combobox", { name: "Search base models" }).fill("Qwen3 0.6B");
            await page.getByRole("option", { name: /^Qwen3 0\.6B/ }).click();
            await page.getByRole("button", { name: "Dataset" }).click();
            await page.getByRole("option", { name: /^Demo card payments/ }).click();
            await page.getByRole("textbox", { name: "Name", exact: true }).fill("Card questions");
            await page.getByText("The task's default").waitFor();
            await settle(page);
            const create = page.getByRole("button", { name: "Create model" });
            await ring(create);
            return mainDownTo(page, create);
        },
    },
    {
        name: "model-overview",
        path: `/models/${CARDS.slug}`,
        async show(page) {
            await heading(page, "Versions").waitFor();
            return mainArea(page);
        },
    },
    {
        name: "index",
        path: `/models/${POLICIES.slug}/index`,
        async show(page) {
            await page.getByText("Up to date").waitFor();
            return mainArea(page);
        },
    },
    {
        name: "train",
        path: `/models/${BANKING.slug}/train`,
        async show(page) {
            await page.getByText("Starts now").waitFor();
            return mainArea(page);
        },
    },
    {
        name: "training-run",
        path: `/models/${CARDS.slug}/versions/1`,
        async show(page) {
            await page.getByText("Held-out loss").first().waitFor();
            return around(page, panel(page, "Training"));
        },
    },
    {
        name: "evaluations",
        path: "/evaluations",
        async show(page) {
            return mainDownTo(page, page.getByRole("table"));
        },
    },
    {
        name: "version-results",
        path: `/evaluations?version=${CARDS.slug}@1`,
        async show(page) {
            return aroundDialog(page, page.getByRole("dialog"));
        },
    },
    {
        name: "version-headline",
        path: `/evaluations?version=${CARDS.slug}@1`,
        async show(page) {
            const dialog = page.getByRole("dialog");
            const whole = await aroundDialog(page, dialog);
            const table = await boxOf(dialog.getByRole("table"));
            return { ...whole, height: table.y + table.height + 28 - whole.y };
        },
    },
    {
        name: "qs-train",
        path: `/models/${BANKING.slug}/train`,
        async show(page) {
            await page.getByText("Starts now").waitFor();
            const submit = page.getByRole("button", { name: /^Train v\d+/ });
            await ring(submit);
            return aroundAll(page, [panel(page, "Training"), submit]);
        },
    },
    {
        name: "qs-use-menu",
        path: `/models/${CARDS.slug}`,
        async show(page) {
            const use = page.getByRole("button", { name: "Use" });
            await use.click();
            const menu = page.getByRole("menu");
            await ring(menu.getByRole("menuitem", { name: "Connect" }));
            const main = await mainArea(page);
            const title = await boxOf(page.getByRole("heading", { level: 1 }));
            const list = await boxOf(menu);
            const top = title.y - 28;
            return {
                x: main.x,
                y: top,
                width: list.x + list.width + 28 - main.x,
                height: list.y + list.height + 28 - top,
            };
        },
    },
    {
        name: "deploy",
        path: `/models/${BANKING.slug}`,
        async show(page) {
            await page.getByRole("button", { name: "Deploy", exact: true }).click();
            const dialog = page.getByRole("dialog");
            await dialog.getByText("GPU class", { exact: true }).waitFor();
            await ring(dialog.getByRole("button", { name: /^Deploy v\d+/ }));
            return aroundDialog(page, dialog);
        },
    },
    {
        name: "playground",
        path: `/playground?model=${POLICIES.slug}`,
        async show(page) {
            await page.getByPlaceholder("Type a message").fill(ASKED);
            await page.keyboard.press("Enter");
            await page.getByText(/^Sources \(/).click();
            return mainArea(page);
        },
    },
    {
        name: "feedback-review",
        path: "/feedback",
        async show(page) {
            await page.getByText(REVIEWED).click();
            await heading(page, "Review feedback").waitFor();
            return mainDownTo(page, page.getByText("Back to the list"), 56);
        },
    },
    {
        name: "dataset",
        path: `/data/datasets/${CARDS.dataset}`,
        async show(page) {
            await page.getByText("Data quality").waitFor();
            return mainArea(page);
        },
    },
    {
        name: "machines",
        path: "/infrastructure/machines",
        async show(page) {
            return mainDownTo(page, page.getByText("All pools"), 48);
        },
    },
    {
        name: "machine",
        path: "/infrastructure/machines",
        async show(page) {
            await page.getByText(GPU_MACHINES[0].host).click();
            return aroundDialog(page, page.getByRole("dialog"));
        },
    },
    {
        name: "monitoring",
        path: "/monitor",
        async show(page) {
            await page.getByText("Requests per minute").waitFor();
            return mainArea(page);
        },
    },
    {
        name: "api-keys",
        path: "/api-keys",
        async show(page) {
            await ring(page.getByRole("button", { name: "Create key" }));
            return mainDownTo(page, page.getByRole("table"));
        },
    },
    {
        name: "security",
        path: "/settings/network",
        async show(page) {
            await heading(page, "Destinations").waitFor();
            return mainArea(page);
        },
    },
];

async function servedAs(context, base) {
    await context.route(`${SHOWN_ORIGIN}/**`, async (route) => {
        const request = route.request();
        const headers = { ...request.headers(), origin: base };
        if (headers.referer) {
            headers.referer = headers.referer.replace(SHOWN_ORIGIN, base);
        }
        try {
            const response = await route.fetch({
                url: request.url().replace(SHOWN_ORIGIN, base),
                headers,
            });
            await route.fulfill({ response });
        } catch (error) {
            if (!String(error).includes("disposed")) throw error;
        }
    });
}

async function frameHero(encoder, theme) {
    const encoded = (name) => readFileSync(join(OUT, `${name}-${theme}.webp`)).toString("base64");
    const data = await encoder.evaluate(
        async ([frame, hero, box, quality]) => {
            const [around, inside] = await Promise.all(
                [frame, hero].map(async (source) => {
                    const image = new Image();
                    image.src = `data:image/webp;base64,${source}`;
                    await image.decode();
                    return image;
                }),
            );
            const canvas = document.createElement("canvas");
            canvas.width = around.naturalWidth;
            canvas.height = around.naturalHeight;
            const context = canvas.getContext("2d");
            context.drawImage(around, 0, 0);
            context.beginPath();
            context.roundRect(box.x, box.y, box.width, box.height, [0, 0, box.radius, box.radius]);
            context.clip();
            const height = (inside.naturalHeight * box.width) / inside.naturalWidth;
            context.drawImage(inside, box.x, box.y, box.width, height);
            return canvas.toDataURL("image/webp", quality).split(",")[1];
        },
        [encoded("hero-framed"), encoded("hero"), HERO_FRAME, WEBP_QUALITY],
    );
    writeFileSync(join(OUT, `hero-framed-${theme}.webp`), Buffer.from(data, "base64"));
}

async function capture(browser, server, storageState, theme, encoder, only, keepGpuPoolOnline) {
    const context = await browser.newContext({
        baseURL: SHOWN_ORIGIN,
        viewport: VIEWPORT,
        deviceScaleFactor: SCALE,
        colorScheme: theme,
        reducedMotion: "reduce",
        storageState,
    });
    await servedAs(context, server.base);
    const page = await context.newPage();
    for (const screen of SCREENS.filter((item) => !only.length || only.includes(item.name))) {
        await keepGpuPoolOnline();
        await page.setViewportSize(screen.viewport ?? VIEWPORT);
        await page.goto(screen.path);
        await settle(page);
        const clip = (await screen.show(page)) ?? undefined;
        await page.evaluate(() => document.activeElement?.blur());
        await shownHome(page, server.home);
        await settle(page);
        const png = await page.screenshot({ clip, animations: "disabled", caret: "hide" });
        writeFileSync(join(OUT, `${screen.name}-${theme}.webp`), await webp(encoder, png));
    }
    await context.close();
}

async function setupCard(page) {
    const card = page
        .locator("form")
        .first()
        .locator("xpath=ancestor::*[contains(@class, 'border')][1]");
    const box = await boxOf(card);
    const logo = await boxOf(page.getByRole("img").first());
    const top = Math.min(box.y, logo.y) - SETUP_ROOM;
    const bottom = box.y + box.height + SETUP_ROOM;
    return {
        x: box.x - SETUP_ROOM * 2,
        y: top,
        width: box.width + SETUP_ROOM * 4,
        height: bottom - top,
    };
}

async function captureSetup(browser, server, encoder) {
    for (const theme of THEMES) {
        const context = await browser.newContext({
            baseURL: SHOWN_ORIGIN,
            viewport: VIEWPORT,
            deviceScaleFactor: SCALE,
            colorScheme: theme,
            reducedMotion: "reduce",
        });
        await servedAs(context, server.base);
        const page = await context.newPage();
        await page.goto(server.setupLink.replace(server.base, SHOWN_ORIGIN));
        await page.getByLabel("Email").fill(ADMIN.email);
        await ring(page.getByRole("button", { name: "Create admin account" }));
        await settle(page);
        await page.evaluate(() => document.activeElement?.blur());
        const clip = await setupCard(page);
        const png = await page.screenshot({ clip, animations: "disabled", caret: "hide" });
        writeFileSync(join(OUT, `setup-${theme}.webp`), await webp(encoder, png));
        await context.close();
    }
}

async function captureGetStarted(browser, server, encoder, storageState) {
    for (const theme of THEMES) {
        const context = await browser.newContext({
            baseURL: SHOWN_ORIGIN,
            viewport: VIEWPORT,
            deviceScaleFactor: SCALE,
            colorScheme: theme,
            reducedMotion: "reduce",
            storageState,
        });
        await servedAs(context, server.base);
        const page = await context.newPage();
        await page.goto("/");
        await page.getByRole("button", { name: "Add the demo model and data" }).waitFor();
        await settle(page);
        const home = await mainDownTo(page, panel(page, "From data to an app"));
        const first = await page.screenshot({ clip: home, animations: "disabled", caret: "hide" });
        writeFileSync(join(OUT, `home-first-${theme}.webp`), await webp(encoder, first));
        await page.getByRole("button", { name: "Add the demo model and data" }).click();
        const dialog = page.getByRole("dialog", { name: "Add demo data and a model" });
        await ring(dialog.getByRole("button", { name: "Add demo data and model" }));
        await settle(page);
        const picked = await page.screenshot({
            clip: await aroundDialog(page, dialog),
            animations: "disabled",
            caret: "hide",
        });
        writeFileSync(join(OUT, `demo-dialog-${theme}.webp`), await webp(encoder, picked));
        await context.close();
    }
}

async function seeded(browser, server, encoder, only) {
    if (!only.length || only.includes("setup")) {
        await captureSetup(browser, server, encoder);
    }
    const context = await browser.newContext({ baseURL: server.base, viewport: VIEWPORT });
    const page = await context.newPage();
    await createAdmin(page, server.setupLink);
    if (!only.length || only.includes("home-first")) {
        await captureGetStarted(browser, server, encoder, await context.storageState());
    }
    const api = client(context);
    await seed(api);
    const secret = await joinGpuPool(api);
    await registerGpuMachines(api, secret);
    await api("POST", `/api/models/${INVOICES.slug}/versions/0/promote`, { pool: GPU_POOL });
    await serving(api, secret, INVOICES.name);
    await api("PUT", "/api/policies/reference_models", { value: true });
    const storageState = await context.storageState();
    await context.close();
    return { storageState, secret };
}

async function main() {
    const only = process.argv.slice(2);
    const folder = mkdtempSync(join(tmpdir(), "minibrain-screenshots-"));
    const browser = await chromium.launch();
    let server = null;
    try {
        server = await startServer(folder);
        const encoder = await browser.newPage();
        mkdirSync(OUT, { recursive: true });
        const { storageState, secret } = await seeded(browser, server, encoder, only);
        const admin = await browser.newContext({ baseURL: server.base, storageState });
        const keepGpuPoolOnline = () => registerGpuMachines(client(admin), secret);
        for (const theme of THEMES) {
            await capture(browser, server, storageState, theme, encoder, only, keepGpuPoolOnline);
            if (!only.length || only.includes("hero")) {
                await frameHero(encoder, theme);
            }
        }
    } finally {
        await browser.close();
        server?.stop();
        rmSync(folder, { recursive: true, force: true });
    }
    const files = SCREENS.flatMap((screen) =>
        THEMES.map((theme) => join(OUT, `${screen.name}-${theme}.webp`)),
    );
    const total = files.reduce(
        (sum, file) => sum + (statSync(file, { throwIfNoEntry: false })?.size ?? 0),
        0,
    );
    console.log(
        `docs screenshots: ${files.length} files, ${Math.round(total / 1024)} KB in docs/assets/screenshots`,
    );
}

await main();
