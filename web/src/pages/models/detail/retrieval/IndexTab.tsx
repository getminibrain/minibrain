import { Busy } from "obp-ui";
import { useState } from "react";
import type { ModelRow } from "~/api/client";
import { useIndex } from "~/api/indexQueries";
import { SectionError } from "~/components/ErrorState";
import { PanelSections, SkeletonPanel } from "~/components/Section";
import { SkeletonFacts, SkeletonRows } from "~/components/Skeletons";
import { useCan } from "~/lib/access";
import { AddSourceDialog } from "./addSource";
import { IndexSettingsDialog } from "./answers";
import { DocumentsSection } from "./documents";
import { SearchDialog } from "./search";
import { IndexSummary } from "./summary";

type Open = "add" | "search" | "settings" | null;

function IndexSkeleton() {
    return (
        <Busy label="Loading the index">
            <PanelSections>
                <SkeletonPanel>
                    <SkeletonFacts rows={6} />
                </SkeletonPanel>
                <SkeletonPanel flush>
                    <SkeletonRows rows={4} lines={2} columns={["icon", "fill", "w-24"]} />
                </SkeletonPanel>
            </PanelSections>
        </Busy>
    );
}

export function IndexTab({ row }: { row: ModelRow }) {
    const can = useCan();
    const index = useIndex(row.key);
    const [open, setOpen] = useState<Open>(null);
    if (index.error && !index.data) {
        return <SectionError error={index.error} retry={index.refetch} />;
    }
    if (!index.data) {
        return <IndexSkeleton />;
    }
    const shut = (next: boolean) => !next && setOpen(null);
    return (
        <PanelSections>
            <IndexSummary
                row={row}
                index={index.data}
                onAdd={() => setOpen("add")}
                onSearch={() => setOpen("search")}
                onSettings={() => setOpen("settings")}
            />
            {can.build && <DocumentsSection row={row} index={index.data} />}
            <AddSourceDialog
                slug={row.key}
                index={index.data}
                open={open === "add"}
                onOpenChange={shut}
            />
            <SearchDialog row={row} open={open === "search"} onOpenChange={shut} />
            <IndexSettingsDialog
                row={row}
                index={index.data}
                open={open === "settings"}
                onOpenChange={shut}
            />
        </PanelSections>
    );
}
