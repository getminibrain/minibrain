import { IconExternalLink } from "@tabler/icons-react";
import { type ReactNode, createContext, useContext } from "react";

type NewTabMode = "off" | "icon" | "quiet";

const NewTabContext = createContext<NewTabMode>("off");

export function NewTabLinks({ quiet = false, children }: { quiet?: boolean; children: ReactNode }) {
    return (
        <NewTabContext.Provider value={quiet ? "quiet" : "icon"}>{children}</NewTabContext.Provider>
    );
}

export function useNewTab(force = false): { target?: "_blank"; rel?: string } {
    const inside = useContext(NewTabContext) !== "off";
    return force || inside ? { target: "_blank", rel: "noopener noreferrer" } : {};
}

export function NewTabIcon({ force = false }: { force?: boolean }) {
    const mode = useContext(NewTabContext);
    if (mode === "quiet" && !force) {
        return <span className="sr-only"> (opens in a new tab)</span>;
    }
    return force || mode === "icon" ? (
        <IconExternalLink
            aria-label="opens in a new tab"
            className="ml-0.5 inline size-3.5 shrink-0"
        />
    ) : null;
}
