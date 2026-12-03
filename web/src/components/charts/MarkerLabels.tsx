import { useChartWidth, usePlotArea, useXAxisScale } from "recharts";

export type ChartMarker = {
    at: number;
    label: string;
    merge?: { part: string; suffix: string };
};

type Spot = { x: number; text: string };
type Placed = { left: number; text: string };

const SAME_MOMENT_PX = 12;
const GAP_PX = 12;
const LIFT_PX = 6;
const RULER_CLASS =
    "pointer-events-none invisible fixed top-0 left-0 whitespace-pre text-sm tabular-nums";

let ruler: HTMLSpanElement | undefined;

function textWidth(text: string): number {
    if (!ruler?.isConnected) {
        ruler = document.createElement("span");
        ruler.className = RULER_CLASS;
        ruler.setAttribute("aria-hidden", "true");
        document.body.append(ruler);
    }
    ruler.textContent = text;
    return ruler.getBoundingClientRect().width;
}

export function mergedLabel(markers: ChartMarker[]): string {
    const [first] = markers;
    const suffix = first.merge?.suffix;
    if (markers.length > 1 && suffix && markers.every((item) => item.merge?.suffix === suffix)) {
        return `${markers.map((item) => item.merge?.part).join(", ")} ${suffix}`;
    }
    return markers.map((item) => item.label).join(", ");
}

function moments(spots: { x: number; marker: ChartMarker }[]): Spot[] {
    const groups: { x: number; markers: ChartMarker[]; last: number }[] = [];
    for (const spot of spots) {
        const open = groups.at(-1);
        if (open && spot.x - open.last <= SAME_MOMENT_PX) {
            open.markers.push(spot.marker);
            open.x = (open.x * (open.markers.length - 1) + spot.x) / open.markers.length;
            open.last = spot.x;
        } else {
            groups.push({ x: spot.x, markers: [spot.marker], last: spot.x });
        }
    }
    return groups.map((group) => ({ x: group.x, text: mergedLabel(group.markers) }));
}

function laidOut(
    spots: (Spot & { width: number })[],
    left: number,
    right: number,
): Placed[] | null {
    const placed: Placed[] = [];
    let edge = left - GAP_PX;
    for (const spot of spots) {
        const start = Math.min(Math.max(spot.x - spot.width / 2, left), right - spot.width);
        if (start < left || start < edge + GAP_PX) {
            return null;
        }
        placed.push({ left: start, text: spot.text });
        edge = start + spot.width;
    }
    return placed;
}

export function placeLabels(
    spots: Spot[],
    left: number,
    right: number,
    measure: (text: string) => number,
): Placed[] {
    const sorted = [...spots]
        .sort((a, b) => a.x - b.x)
        .map((spot) => ({ ...spot, width: measure(spot.text) }));
    const last = sorted.length - 1;
    for (let stride = 1; stride <= sorted.length; stride++) {
        const kept = sorted.filter((_, index) => (last - index) % stride === 0);
        const placed = laidOut(kept, left, right);
        if (placed) {
            return placed;
        }
    }
    return [];
}

export function MarkerLabels({
    markers,
    merge = false,
}: { markers: ChartMarker[]; merge?: boolean }) {
    const scale = useXAxisScale();
    const plot = usePlotArea();
    const width = useChartWidth();
    if (!scale || !plot || !width || markers.length === 0) {
        return null;
    }
    const spots = markers
        .flatMap((marker) => {
            const x = scale(marker.at);
            const inside = x !== undefined && x >= plot.x - 0.5 && x <= plot.x + plot.width + 0.5;
            return inside ? [{ x, marker }] : [];
        })
        .sort((a, b) => a.x - b.x);
    const shown = merge
        ? moments(spots)
        : spots.map((spot) => ({ x: spot.x, text: spot.marker.label }));
    return (
        <g>
            {placeLabels(shown, plot.x, width, textWidth).map((item) => (
                <text
                    key={`${item.left}-${item.text}`}
                    x={item.left}
                    y={plot.y - LIFT_PX}
                    fill="var(--muted-foreground)"
                    fontSize="var(--type-sm)"
                >
                    {item.text}
                </text>
            ))}
        </g>
    );
}
