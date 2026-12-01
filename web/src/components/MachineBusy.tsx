import { IconGauge } from "@tabler/icons-react";
import { Link } from "obp-ui";
import { useRailCollapsed } from "obp-ui/shell";
import { useMemo, useRef } from "react";
import { usePools } from "~/api/queries";
import { type Pressure, pressures } from "./busy";

const INFRASTRUCTURE = "/infrastructure";

function summary(found: Pressure[]): string {
    const [worst] = found;
    const more = found.length > 1 ? ` and ${found.length - 1} more` : "";
    return `${worst.host} is busy${more}: ${worst.reason}${worst.work ? `, ${worst.work}` : ""}`;
}

export function MachineBusy() {
    const pools = usePools();
    const collapsed = useRailCollapsed();
    const since = useRef(new Map<string, number>());
    const updated = pools.dataUpdatedAt;
    const found = useMemo(
        () =>
            pressures(
                (pools.data ?? []).flatMap((pool) => pool.nodes),
                since.current,
                updated || Date.now(),
            ),
        [pools.data, updated],
    );
    if (found.length === 0) {
        return null;
    }
    const [worst] = found;
    const label = summary(found);
    if (collapsed) {
        return (
            <Link
                href={INFRASTRUCTURE}
                aria-label={label}
                title={label}
                className="mb-1 flex h-8 items-center justify-center rounded-md hover:bg-secondary"
            >
                <IconGauge className="size-4 text-warning" />
            </Link>
        );
    }
    return (
        <Link
            href={INFRASTRUCTURE}
            title={label}
            className="group/busy mb-1 flex items-start gap-2 rounded-md border border-warning/40 bg-warning-soft px-2.5 py-2"
        >
            <IconGauge className="mt-0.5 size-4 shrink-0 text-warning" />
            <span className="flex min-w-0 flex-col">
                <span className="truncate font-medium text-warning group-hover/busy:underline">
                    {found.length > 1
                        ? `${worst.host} and ${found.length - 1} more busy`
                        : `${worst.host} is busy`}
                </span>
                <span className="truncate text-sm text-muted-foreground tabular-nums">
                    {worst.reason}
                </span>
                {worst.work && (
                    <span className="truncate text-sm text-muted-foreground">{worst.work}</span>
                )}
            </span>
        </Link>
    );
}
