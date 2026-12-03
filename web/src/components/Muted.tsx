import type { ReactNode } from "react";

export function Muted({ children = "–" }: { children?: ReactNode }) {
    return <span className="text-muted-foreground">{children}</span>;
}
