import type { DemoDataInfo } from "~/api/client";
import { count } from "./format";

export function demoTask(demo: DemoDataInfo): string {
    return demo.labels > 0 ? `${count(demo.labels)} labels` : demo.task;
}
