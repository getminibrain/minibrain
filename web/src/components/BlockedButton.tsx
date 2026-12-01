import { Button, Tooltip, TooltipContent, TooltipTrigger } from "obp-ui";
import type { ComponentProps, ReactNode } from "react";

export function BlockedButton({
    reason,
    variant,
    size,
    label,
    children,
}: {
    reason: string;
    variant?: ComponentProps<typeof Button>["variant"];
    size?: ComponentProps<typeof Button>["size"];
    label?: string;
    children: ReactNode;
}) {
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span className="inline-flex">
                    <Button variant={variant} size={size} aria-label={label} disabled>
                        {children}
                    </Button>
                </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs">{reason}</TooltipContent>
        </Tooltip>
    );
}
