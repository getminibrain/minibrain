import { IconPackages } from "@tabler/icons-react";
import { useCan } from "~/lib/access";
import { AddDemoDataButton } from "../data/AddDemoData";

export function ModelsEmpty() {
    const can = useCan();
    return (
        <div className="flex flex-col items-center gap-4 py-10">
            <IconPackages
                aria-hidden="true"
                className="size-10 text-muted-foreground"
                strokeWidth={1.5}
            />
            <div className="flex flex-col items-center gap-1">
                <h2 className="text-lg font-semibold">No models yet</h2>
                <p className="text-base text-muted-foreground">
                    Create a model from a base and your data, or try one with demo data.
                </p>
            </div>
            {can.build && <AddDemoDataButton label="Add a demo model" start={{ model: true }} />}
        </div>
    );
}
