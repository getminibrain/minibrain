import { cn, getTheme, onThemeChange } from "obp-ui";
import { useId, useSyncExternalStore } from "react";
import {
    MARK_BOLT,
    MARK_BOLT_WIDTH,
    MARK_BRAIN,
    MARK_GLYPH,
    MARK_GLYPH_TRANSFORM,
    MARK_TILES,
    PRODUCT_NAME,
} from "./mark";
import { LOCKUP_MARK, LOCKUP_VIEWBOX, WORDMARK, WORDMARK_OFFSET } from "./wordmark";

const MARK_VIEWBOX = "0 0 64 64";

function useTile(): string {
    return MARK_TILES[useSyncExternalStore(onThemeChange, getTheme)];
}

function MarkShapes() {
    const tile = useTile();
    const mask = `mark-bolt-${useId().replace(/[^A-Za-z0-9_-]/g, "")}`;
    return (
        <>
            <circle cx="32" cy="32" r="32" fill={tile} />
            <g transform={MARK_GLYPH_TRANSFORM}>
                <mask id={mask} maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">
                    <rect width="64" height="64" fill="#fff" />
                    <path
                        d={MARK_BOLT}
                        fill="none"
                        stroke="#000"
                        strokeWidth={MARK_BOLT_WIDTH}
                        strokeLinejoin="miter"
                        strokeMiterlimit="12"
                    />
                </mask>
                <path d={MARK_BRAIN} fill={MARK_GLYPH} mask={`url(#${mask})`} />
            </g>
        </>
    );
}

export function BrandMark({
    size = 20,
    label,
    className,
}: { size?: number; label?: string; className?: string }) {
    const classes = cn("shrink-0 select-none", className);
    if (label) {
        return (
            <svg
                viewBox={MARK_VIEWBOX}
                width={size}
                height={size}
                role="img"
                aria-label={label}
                className={classes}
            >
                <MarkShapes />
            </svg>
        );
    }
    return (
        <svg
            viewBox={MARK_VIEWBOX}
            width={size}
            height={size}
            aria-hidden="true"
            className={classes}
        >
            <MarkShapes />
        </svg>
    );
}

export function BrandLockup({ large = false, className }: { large?: boolean; className?: string }) {
    return (
        <svg
            viewBox={LOCKUP_VIEWBOX}
            role="img"
            aria-label={PRODUCT_NAME}
            className={cn("w-auto shrink-0 text-foreground", large ? "h-6.5" : "h-4.5", className)}
        >
            <svg
                viewBox={MARK_VIEWBOX}
                x={LOCKUP_MARK.x}
                y={LOCKUP_MARK.y}
                width={LOCKUP_MARK.size}
                height={LOCKUP_MARK.size}
                aria-hidden="true"
            >
                <MarkShapes />
            </svg>
            <path fill="currentColor" transform={`translate(${WORDMARK_OFFSET} 0)`} d={WORDMARK} />
        </svg>
    );
}
