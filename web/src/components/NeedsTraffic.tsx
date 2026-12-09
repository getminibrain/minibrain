import { Tooltip, TooltipContent, TooltipTrigger, cn } from "obp-ui";
import {
    NEEDS_TRAFFIC,
    type TrafficMetric,
    type TrafficStats,
    costNeedsTraffic,
    metricText,
} from "~/lib/traffic";

export function NeedsTraffic({ dash = "–", className }: { dash?: string; className?: string }) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className={cn("text-muted-foreground", className)}>{dash}</span>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-normal">{NEEDS_TRAFFIC}</TooltipContent>
        </Tooltip>
    );
}

export function MetricFigure({ metric, totals }: { metric: TrafficMetric; totals: TrafficStats }) {
    if (metric === "cost" && costNeedsTraffic(totals)) {
        return <NeedsTraffic />;
    }
    return metricText(metric, totals);
}
