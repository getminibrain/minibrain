export type AxisFormat = (value: number, step: number) => string;
export type AxisUnit = (top: number) => number;

const EXACT_DIGITS = 6;
const SPARE_DIGITS = 2;
const TOLERANCE = 1e-9;
const COMPACT_UNITS = [1e12, 1e9, 1e6, 1e3];
const BYTE_UNITS: [number, string][] = [
    [1024 ** 4, "TB"],
    [1024 ** 3, "GB"],
    [1024 ** 2, "MB"],
    [1024, "KB"],
];

function stepDigits(step: number): number {
    const size = Math.abs(step);
    if (size === 0 || !Number.isFinite(size)) {
        return 0;
    }
    const enough = Math.max(0, Math.ceil(-Math.log10(size)) + SPARE_DIGITS);
    for (let digits = 0; digits < EXACT_DIGITS; digits++) {
        const scaled = size * 10 ** digits;
        if (Math.abs(scaled - Math.round(scaled)) <= TOLERANCE * Math.max(1, scaled)) {
            return Math.min(digits, enough);
        }
    }
    return Math.min(EXACT_DIGITS, enough);
}

export function axisNumber(value: number, step: number): string {
    const digits = stepDigits(step);
    return value.toLocaleString(undefined, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    });
}

export function axisCount(value: number, step: number): string {
    const unit = COMPACT_UNITS.find((size) => Math.abs(value) >= size) ?? 1;
    return value.toLocaleString(undefined, {
        notation: "compact",
        maximumFractionDigits: stepDigits(step / unit),
    });
}

export function axisShare(value: number, step: number): string {
    return `${axisNumber(value * 100, step * 100)}%`;
}

export function axisDuration(milliseconds: number, step: number): string {
    const seconds = Math.abs(milliseconds) >= 1000 || (milliseconds === 0 && step >= 1000);
    return seconds
        ? `${axisNumber(milliseconds / 1000, step / 1000)} s`
        : `${axisNumber(milliseconds, step)} ms`;
}

export function byteUnit(top: number): number {
    return (BYTE_UNITS.find(([size]) => top >= size) ?? BYTE_UNITS[BYTE_UNITS.length - 1])[0];
}

export function axisBytes(value: number, step: number): string {
    if (value === 0) {
        return "0";
    }
    const [size, name] =
        BYTE_UNITS.find(([unit]) => Math.abs(value) >= unit) ?? BYTE_UNITS[BYTE_UNITS.length - 1];
    return `${axisNumber(value / size, step / size)} ${name}`;
}

type TickOptions = {
    count: number;
    integer?: boolean;
    zero?: boolean;
    fixed?: [number, number];
    unit?: AxisUnit;
};

const MULTIPLES = [1, 2, 2.5, 5];
const WHOLE_MULTIPLES = [1, 2, 5];
const PRECISION = 12;

function nextStep(step: number, integer: boolean): number {
    const power = 10 ** Math.floor(Math.log10(step) + TOLERANCE);
    const multiples = integer && power < 10 ? WHOLE_MULTIPLES : MULTIPLES;
    const multiple = multiples.find((item) => item * power > step * (1 + TOLERANCE));
    return multiple ? multiple * power : power * 10;
}

function firstStep(raw: number, integer: boolean): number {
    const least = integer ? Math.max(raw, 1) : raw;
    const power = 10 ** Math.floor(Math.log10(least) + TOLERANCE);
    const multiples = integer && power < 10 ? WHOLE_MULTIPLES : MULTIPLES;
    const multiple = multiples.find((item) => item * power >= least * (1 - TOLERANCE));
    return multiple ? multiple * power : power * 10;
}

function onStep(value: number, step: number): boolean {
    return Number.isInteger(Number((value / step).toPrecision(PRECISION)));
}

function niceTicks(
    low: number,
    high: number,
    count: number,
    integer: boolean,
    anchored: boolean,
): number[] {
    if (!(high > low) || !Number.isFinite(high - low)) {
        return [low];
    }
    const intervals = Math.max(1, count - 1);
    const most = intervals + 1;
    let step = firstStep((high - low) / intervals, integer);
    for (;;) {
        const first = Math.floor(low / step + TOLERANCE);
        const last = Math.ceil(high / step - TOLERANCE);
        if (anchored && !onStep(low, step)) {
            if (step >= high - low) {
                return niceTicks(low, high, count, integer, false);
            }
        } else if (last - first <= most) {
            return Array.from({ length: last - first + 1 }, (_, index) =>
                Number(((first + index) * step).toPrecision(PRECISION)),
            );
        }
        step = nextStep(step, integer);
    }
}

function scaled(
    low: number,
    high: number,
    count: number,
    integer: boolean,
    unit: number,
    anchored = false,
) {
    return niceTicks(low / unit, high / unit, count, integer, anchored).map((tick) => tick * unit);
}

function spread(low: number, high: number, size: number): [number, number] {
    if (low !== high) {
        return [low, high];
    }
    const pad = Math.abs(low) / 2;
    return pad === 0 ? [0, size] : [low - pad, high + pad];
}

export function axisTicks(
    values: number[],
    { count, integer = false, zero = false, fixed, unit }: TickOptions,
): number[] {
    if (fixed) {
        const [low, high] = fixed;
        const size = unit?.(Math.max(Math.abs(low), Math.abs(high))) ?? 1;
        const slack = (high - low) * TOLERANCE;
        const inside = scaled(low, high, count, integer, size, true).filter(
            (tick) => tick >= low - slack && tick <= high + slack,
        );
        return inside.length > 1 ? inside : [low, high];
    }
    const known = values.filter(Number.isFinite);
    const pool = zero ? [...known, 0] : known;
    if (pool.length === 0) {
        return scaled(0, 1, count, integer, 1);
    }
    const low = Math.min(...pool);
    const high = Math.max(...pool);
    const size = unit?.(Math.max(Math.abs(low), Math.abs(high))) ?? 1;
    return scaled(...spread(low, high, size), count, integer, size);
}

export function tickStep(ticks: number[]): number {
    return ticks.length > 1 ? ticks[1] - ticks[0] : Math.abs(ticks[0] ?? 1) || 1;
}
