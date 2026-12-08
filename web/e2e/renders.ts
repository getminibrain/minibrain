import type { Page } from "@playwright/test";

type Fiber = {
    tag: number;
    type: unknown;
    flags: number;
    memoizedProps: Record<string, unknown> | null;
    child: Fiber | null;
    sibling: Fiber | null;
    return: Fiber | null;
};

type Counter = { rows: string[] };

declare global {
    interface Window {
        __rowRenders?: Counter;
    }
}

export async function countRowRenders(page: Page): Promise<void> {
    await page.addInitScript(() => {
        const PERFORMED_WORK = 1;
        const HOST = 5;
        const COMPONENTS = new Set([0, 11, 14, 15]);
        const counter: Counter = { rows: [] };
        window.__rowRenders = counter;
        const owner = (fiber: Fiber): Fiber | null => {
            for (let found = fiber.return; found; found = found.return) {
                if (COMPONENTS.has(found.tag)) {
                    return found;
                }
            }
            return null;
        };
        const visit = (start: Fiber | null) => {
            const stack: Fiber[] = start ? [start] : [];
            while (stack.length > 0) {
                const fiber = stack.pop() as Fiber;
                const id = fiber.memoizedProps?.["data-row-id"];
                if (fiber.tag === HOST && fiber.type === "tr" && typeof id === "string") {
                    const parent = owner(fiber);
                    if (parent && (parent.flags & PERFORMED_WORK) === PERFORMED_WORK) {
                        counter.rows.push(id);
                    }
                }
                if (fiber.sibling) stack.push(fiber.sibling);
                if (fiber.child) stack.push(fiber.child);
            }
        };
        let renderers = 0;
        Object.defineProperty(window, "__REACT_DEVTOOLS_GLOBAL_HOOK__", {
            configurable: true,
            value: {
                supportsFiber: true,
                renderers: new Map(),
                inject: () => {
                    renderers += 1;
                    return renderers;
                },
                onCommitFiberRoot: (_id: number, root: { current: Fiber }) => visit(root.current),
                onCommitFiberUnmount: () => undefined,
                onPostCommitFiberRoot: () => undefined,
                checkDCE: () => undefined,
            },
        });
    });
}

export async function rowRendersDuring(page: Page, action: () => Promise<void>): Promise<string[]> {
    await page.evaluate(() => {
        if (window.__rowRenders) window.__rowRenders.rows = [];
    });
    await action();
    await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 50))),
    );
    return page.evaluate(() => window.__rowRenders?.rows ?? []);
}
