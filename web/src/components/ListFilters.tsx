import { Button } from "obp-ui";
import type { ReactNode } from "react";

export function ClearFilters({ shown, onClear }: { shown: boolean; onClear: () => void }) {
    return shown ? (
        <Button variant="ghost" onClick={onClear}>
            Clear filters
        </Button>
    ) : null;
}

export function NoMatches({ children, onClear }: { children: ReactNode; onClear: () => void }) {
    return (
        <div className="flex flex-wrap items-center gap-2">
            <p className="text-muted-foreground">{children}</p>
            <Button variant="outline" onClick={onClear}>
                Clear filters
            </Button>
        </div>
    );
}
